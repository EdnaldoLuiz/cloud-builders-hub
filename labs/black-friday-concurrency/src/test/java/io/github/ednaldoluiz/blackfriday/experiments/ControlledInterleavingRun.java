package io.github.ednaldoluiz.blackfriday.experiments;

import io.github.ednaldoluiz.blackfriday.model.Order;
import io.github.ednaldoluiz.blackfriday.config.LabResources;
import io.github.ednaldoluiz.blackfriday.config.ManagedLabGuard;
import io.github.ednaldoluiz.blackfriday.repository.OrderRepository;
import io.github.ednaldoluiz.blackfriday.repository.ProductRepository;
import java.net.InetSocketAddress;
import java.net.ServerSocket;
import java.net.URI;
import java.nio.file.Files;
import java.nio.file.Path;
import java.time.Duration;
import java.util.ArrayList;
import java.util.List;
import java.util.concurrent.TimeUnit;
import org.junit.jupiter.api.Test;
import software.amazon.awssdk.auth.credentials.AwsBasicCredentials;
import software.amazon.awssdk.auth.credentials.StaticCredentialsProvider;
import software.amazon.awssdk.regions.Region;
import software.amazon.awssdk.services.dynamodb.DynamoDbClient;

import static io.github.ednaldoluiz.blackfriday.experiments.ConcurrentPurchaseRunner.Outcome.*;
import static org.junit.jupiter.api.Assertions.*;

/** Explicitly selected manual entry point, not default Surefire discovery. */
class ControlledInterleavingRun {
    record Plan(String experiment, String strategy, String mode, List<Integer> ports,
                int attempts, int finalStock, int newOrders) {
        static Plan from(String experiment) {
            return switch (experiment) {
                case "EXP01" -> new Plan(experiment, "naive", "barrier", List.of(8080), 2, 0, 2);
                case "EXP02" -> new Plan(experiment, "local-lock", "none", List.of(8080), 2, 0, 1);
                case "EXP03" -> new Plan(experiment, "local-lock", "barrier", List.of(8080, 8081), 2, 0, 2);
                case "EXP04a" -> new Plan(experiment, "conditional", "none", List.of(8080, 8081), 2, 0, 1);
                case "EXP04b" -> new Plan(experiment, "conditional", "collision", List.of(8080), 1, 0, 0);
                case "EXP05a" -> new Plan(experiment, "transactional", "none", List.of(8080, 8081), 2, 0, 1);
                case "EXP05b" -> new Plan(experiment, "transactional", "none", List.of(8080, 8081), 100, 0, 10);
                case "EXP05c" -> new Plan(experiment, "transactional", "collision", List.of(8080), 1, 1, 0);
                default -> throw new IllegalArgumentException("Use an experiment ID from the eight-scenario matrix");
            };
        }
        int initialStock() { return experiment.equals("EXP05b") ? 10 : 1; }
        int expectedTechnical() { return mode.equals("collision") ? 1 : 0; }
        int expectedRejections() { return attempts - newOrders - expectedTechnical(); }
    }

    record Snapshot(int stock, List<Order> orders) {
        static Snapshot read(DynamoDbClient client, LabResources resources) {
            int stock = new ProductRepository(client, resources).findById(ConcurrentPurchaseRunner.PRODUCT)
                    .orElseThrow().stock();
            var orders = new OrderRepository(client, resources).findAll().stream()
                    .filter(o -> ConcurrentPurchaseRunner.PRODUCT.equals(o.productId())).toList();
            return new Snapshot(stock, orders);
        }
    }

    @Test
    void run() throws Exception {
        if (!"true".equals(System.getProperty("lab.controlled.confirm"))) {
            throw new IllegalArgumentException("Stop all writers, prepare dedicated data and confirm explicitly");
        }
        Plan plan = Plan.from(System.getProperty("lab.controlled.experiment", ""));
        String environment = System.getProperty("lab.controlled.environment", "local");
        if (!List.of("local", "aws").contains(environment)) {
            throw new IllegalArgumentException("Use local or aws experiment environment");
        }
        ManagedRunConfig managed = environment.equals("aws") ? ManagedRunConfig.from(System.getenv()) : null;
        String output = System.getProperty("lab.evidence.dir", "");
        if (managed != null && (output.isBlank()
                || !Path.of(output).toAbsolutePath().normalize().startsWith(
                        Path.of("target", "aws-experiment-evidence").toAbsolutePath().normalize()))) {
            throw new IllegalStateException("Managed run requires a dedicated AWS evidence directory");
        }
        if (managed != null && !Files.isDirectory(Path.of(output))) {
            throw new IllegalStateException("Create the AWS run evidence directory first");
        }
        LabResources resources = managed == null ? LabResources.local() : managed.resources();
        for (int port : plan.ports()) {
            try (var probe = new ServerSocket()) {
                probe.bind(new InetSocketAddress("127.0.0.1", port));
            }
        }
        try (var credentials = managed == null ? null :
                     software.amazon.awssdk.auth.credentials.ProfileCredentialsProvider.create(
                             managed.environment().getRequiredProperty("lab.aws.app-profile"));
             var client = managed == null ? localClient() : ManagedLabGuard.client(credentials)) {
            if (managed != null) {
                ManagedLabGuard.verify(managed.environment(), resources, credentials, client);
                System.out.println("MANAGED_PREFLIGHT verified dedicated tables and account");
            }
            Snapshot before = Snapshot.read(client, resources);
            assertEquals(plan.initialStock(), before.stock(), "Prepare the correct scenario before this run");
            var expectedBaseline = plan.mode().equals("collision")
                    ? List.of(new Order(ControlledServer.COLLISION_ID, ConcurrentPurchaseRunner.PRODUCT,
                            ControlledServer.COLLISION_TIME)) : List.<Order>of();
            assertEquals(expectedBaseline, before.orders(), "Incorrect baseline orders; no purchases sent");
            System.out.println("BASELINE experiment=" + plan.experiment() + " " + before);

            Path evidence = output.isBlank() ? null : Path.of(output).toAbsolutePath();
            var logs = evidence == null
                    ? Files.createTempDirectory(Path.of("target"), "controlled-" + plan.experiment() + "-").toAbsolutePath()
                    : Files.createDirectory(evidence.resolve("children"));
            System.out.println("CHILD_LOGS " + logs);
            var children = new ArrayList<Process>();
            try (var barrier = plan.mode().equals("barrier")
                    ? new ReadBarrier(plan.ports().size() == 1 ? List.of(8080, 8080) : plan.ports()) : null) {
                ConcurrentPurchaseRunner.Run run;
                List<ReadBarrier.Arrival> arrivals = List.of();
                try {
                    for (int port : plan.ports()) {
                        startChild(plan, port, barrier == null ? 0 : barrier.port(), logs, children, environment);
                    }
                    if (barrier != null) {
                        barrier.start();
                    }
                    run = new ConcurrentPurchaseRunner().execute(
                            new ConcurrentPurchaseRunner.Config(plan.strategy(), plan.attempts(), plan.ports()));
                    run.print();
                    if (barrier != null) {
                        arrivals = barrier.finish();
                        assertEquals(2, arrivals.size());
                    }
                } finally {
                    stopChildren(children);
                }

                Snapshot after = Snapshot.read(client, resources);
                var baselineIds = before.orders().stream().map(Order::orderId).toList();
                var newOrders = after.orders().stream().filter(o -> !baselineIds.contains(o.orderId())).toList();
                System.out.printf("FINAL stock=%d newOrders=%d existingOrders=%d%n",
                        after.stock(), newOrders.size(), after.orders().size() - newOrders.size());
                System.out.println("PERSISTED " + after.orders());

                boolean collisionVerified = false;
                if (plan.mode().equals("collision")) {
                    String childLog = Files.readString(logs.resolve("server-8080.log"));
                    collisionVerified = childLog.contains(plan.strategy().equals("conditional")
                            ? "ConditionalCheckFailedException" : "TransactionCanceledException")
                            && (!plan.strategy().equals("transactional") || childLog.contains("ConditionalCheckFailed"));
                }
                var evaluation = ExperimentEvidence.evaluate(plan, before, after, run, arrivals, collisionVerified);
                if (evidence != null) {
                    ExperimentEvidence.write(evidence, plan, before, after, run, arrivals, evaluation,
                            managed == null ? "local" : "aws-local-jvm");
                }
                System.out.println("INVARIANTS " + evaluation);
                assertTrue(evaluation.expectedOutcomeMatches(),
                        "Observed result differs from the planned hypothesis; retain evidence and reconcile before reset");
                System.out.println("CONTROLLED_RESULT " + plan.experiment() + " verified");
            }
        }
    }

    private static DynamoDbClient localClient() {
        return DynamoDbClient.builder().endpointOverride(URI.create("http://127.0.0.1:8000"))
                .region(Region.US_EAST_1).credentialsProvider(StaticCredentialsProvider.create(
                        AwsBasicCredentials.create("local", "local")))
                .overrideConfiguration(c -> c.apiCallTimeout(Duration.ofSeconds(10))).build();
    }

    private static void startChild(Plan plan, int port, int barrierPort, Path logs,
                                   List<Process> children, String environment) throws Exception {
        String java = Path.of(System.getProperty("java.home"), "bin", "java").toString();
        String classpath = System.getProperty("surefire.test.class.path");
        if (classpath == null || classpath.isBlank()) {
            throw new IllegalStateException("Surefire test classpath unavailable");
        }
        Path log = logs.resolve("server-" + port + ".log");
        Process process = new ProcessBuilder(java, "-cp", classpath, ControlledServer.class.getName(),
                plan.strategy(), Integer.toString(port), plan.mode(), Integer.toString(barrierPort), environment)
                .redirectErrorStream(true).redirectOutput(log.toFile()).start();
        children.add(process);
        String marker = "CONTROLLED_READY pid=" + process.pid() + " port=" + port;
        long deadline = System.nanoTime() + TimeUnit.SECONDS.toNanos(45);
        while (System.nanoTime() < deadline) {
            if (!process.isAlive()) {
                throw new IllegalStateException("Child exited before startup; inspect " + log);
            }
            if (Files.exists(log) && Files.readString(log).contains(marker)) {
                System.out.println(marker);
                return;
            }
            Thread.sleep(100);
        }
        throw new IllegalStateException("Child startup timed out; inspect " + log);
    }

    private static void stopChildren(List<Process> children) throws InterruptedException {
        for (Process process : children) {
            process.destroy();
        }
        boolean forced = false;
        for (Process process : children) {
            if (!process.waitFor(10, TimeUnit.SECONDS)) {
                forced = true;
                process.destroyForcibly();
                if (!process.waitFor(5, TimeUnit.SECONDS)) {
                    throw new IllegalStateException("Child did not terminate: " + process.pid());
                }
            }
        }
        if (forced) {
            throw new IllegalStateException("Forced child termination; inspect and reconcile before reset");
        }
    }
}
