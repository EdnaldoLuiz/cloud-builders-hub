package io.github.ednaldoluiz.blackfriday.experiments;

import io.github.ednaldoluiz.blackfriday.model.Order;
import java.io.IOException;
import java.nio.charset.StandardCharsets;
import java.nio.file.Files;
import java.nio.file.Path;
import java.nio.file.StandardOpenOption;
import java.util.ArrayList;
import java.util.Arrays;
import java.util.List;
import java.util.Objects;
import java.util.stream.Collectors;
import org.springframework.boot.SpringBootVersion;

import static io.github.ednaldoluiz.blackfriday.experiments.ConcurrentPurchaseRunner.Outcome.*;

final class ExperimentEvidence {
    record Evaluation(int newOrders, int oversoldUnits, boolean nonnegativeStock,
                      boolean noOverselling, boolean inventoryBalance, boolean baselineUnchanged,
                      boolean confirmedIdsMatch, boolean expectedOutcomeMatches) {}

    static List<Order> newOrders(ControlledInterleavingRun.Snapshot before,
                                 ControlledInterleavingRun.Snapshot after) {
        var ids = before.orders().stream().map(Order::orderId).collect(Collectors.toSet());
        return after.orders().stream().filter(o -> !ids.contains(o.orderId())).toList();
    }

    static Evaluation evaluate(ControlledInterleavingRun.Plan plan,
                               ControlledInterleavingRun.Snapshot before,
                               ControlledInterleavingRun.Snapshot after,
                               ConcurrentPurchaseRunner.Run run, List<ReadBarrier.Arrival> arrivals,
                               boolean collisionVerified) {
        var newOrders = newOrders(before, after);
        int count = newOrders.size();
        boolean nonnegative = after.stock() >= 0;
        int oversold = Math.max(0, count - before.stock());
        boolean balance = (long) after.stock() + count == before.stock();
        boolean baselineUnchanged = after.orders().containsAll(before.orders());
        var confirmed = run.attempts().stream().filter(a -> a.outcome() == CONFIRMED)
                .map(ConcurrentPurchaseRunner.Attempt::orderId).sorted().toList();
        boolean confirmedMatch = confirmed.equals(newOrders.stream().map(Order::orderId).sorted().toList());
        var expectedPorts = plan.ports().size() == 1
                ? List.of(plan.ports().getFirst(), plan.ports().getFirst()) : plan.ports();
        boolean barrierMatches = !plan.mode().equals("barrier") ? arrivals.isEmpty()
                : arrivals.stream().map(ReadBarrier.Arrival::port).sorted().toList()
                    .equals(expectedPorts.stream().sorted().toList())
                    && arrivals.stream().allMatch(a -> a.observedStock() == 1);
        boolean collisionMatches = !plan.mode().equals("collision") || (collisionVerified
                && run.attempts().size() == 1
                && Objects.equals(run.attempts().getFirst().status(), 500)
                && "INTERNAL_ERROR".equals(run.attempts().getFirst().detail()));
        boolean expected = before.stock() == plan.initialStock()
                && after.stock() == plan.finalStock() && count == plan.newOrders()
                && baselineUnchanged && confirmedMatch && barrierMatches && collisionMatches
                && run.strategy().equals(plan.strategy()) && run.attempts().size() == plan.attempts()
                && run.count(CONFIRMED) == plan.newOrders()
                && run.count(OUT_OF_STOCK) == plan.expectedRejections()
                && run.count(TECHNICAL_FAILURE) == plan.expectedTechnical();
        return new Evaluation(count, oversold, nonnegative, oversold == 0, balance,
                baselineUnchanged, confirmedMatch, expected);
    }

    static void write(Path dir, ControlledInterleavingRun.Plan plan,
                      ControlledInterleavingRun.Snapshot before, ControlledInterleavingRun.Snapshot after,
                      ConcurrentPurchaseRunner.Run run, List<ReadBarrier.Arrival> arrivals,
                      Evaluation evaluation) throws IOException {
        write(dir, plan, before, after, run, arrivals, evaluation, "local");
    }

    static void write(Path dir, ControlledInterleavingRun.Plan plan,
                      ControlledInterleavingRun.Snapshot before, ControlledInterleavingRun.Snapshot after,
                      ConcurrentPurchaseRunner.Run run, List<ReadBarrier.Arrival> arrivals,
                      Evaluation evaluation, String environment) throws IOException {
        if (!List.of("local", "aws-local-jvm").contains(environment)) {
            throw new IllegalArgumentException("Unknown evidence environment");
        }
        String repetition = System.getProperty("lab.evidence.repetition", "");
        String phase = System.getProperty("lab.evidence.phase", "smoke");
        String commit = System.getProperty("lab.evidence.commit", "");
        String runId = dir.getFileName().toString();
        var attempts = new ArrayList<String>();
        attempts.add(row("run_id", "attempt", "port", "outcome", "http_status", "order_id", "detail"));
        for (var a : run.attempts()) {
            attempts.add(row(runId, a.number(), a.port(), a.outcome(), a.status(), a.orderId(), a.detail()));
        }
        save(dir, "attempts.csv", attempts);
        var orders = new ArrayList<String>();
        orders.add(row("run_id", "snapshot", "order_id", "product_id", "created_at_utc"));
        appendOrders(orders, runId, "before", before.orders());
        appendOrders(orders, runId, "after", after.orders());
        save(dir, "orders.csv", orders);
        var reads = new ArrayList<String>();
        reads.add(row("run_id", "arrival", "port", "observed_stock"));
        for (int i = 0; i < arrivals.size(); i++) {
            var a = arrivals.get(i);
            reads.add(row(runId, i + 1, a.port(), a.observedStock()));
        }
        save(dir, "barrier.csv", reads);
        // Summary is written last; missing summary means incomplete evidence.
        save(dir, "summary.csv", List.of(
                row("run_id", "phase", "experiment", "repetition", "environment", "commit", "started_at_utc",
                        "java_runtime", "spring_boot", "strategy", "fixture", "instances", "ports",
                        "initial_stock", "baseline_orders", "attempts", "confirmed", "out_of_stock",
                        "technical_failures", "expected_technical_failures", "final_stock", "final_orders",
                        "new_orders", "oversold_units", "nonnegative_stock", "no_overselling",
                        "inventory_balance", "baseline_unchanged", "confirmed_ids_match", "expected_outcome_matches"),
                row(runId, phase, plan.experiment(), repetition, environment, commit, run.startedAt(),
                        System.getProperty("java.runtime.version"), SpringBootVersion.getVersion(), plan.strategy(),
                        plan.mode(), plan.ports().size(), plan.ports().stream().map(String::valueOf)
                                .collect(Collectors.joining(";")), before.stock(), before.orders().size(),
                        run.attempts().size(), run.count(CONFIRMED), run.count(OUT_OF_STOCK),
                        run.count(TECHNICAL_FAILURE), plan.expectedTechnical(), after.stock(), after.orders().size(),
                        evaluation.newOrders(), evaluation.oversoldUnits(), evaluation.nonnegativeStock(),
                        evaluation.noOverselling(), evaluation.inventoryBalance(), evaluation.baselineUnchanged(),
                        evaluation.confirmedIdsMatch(), evaluation.expectedOutcomeMatches())));
    }

    private static void appendOrders(List<String> rows, String runId, String snapshot, List<Order> orders) {
        orders.stream().sorted(java.util.Comparator.comparing(Order::orderId))
                .forEach(o -> rows.add(row(runId, snapshot, o.orderId(), o.productId(), o.createdAt())));
    }

    static String row(Object... values) {
        return Arrays.stream(values).map(v -> v == null ? "" : v.toString()).map(v ->
                v.indexOf(',') >= 0 || v.indexOf('"') >= 0 || v.indexOf('\n') >= 0 || v.indexOf('\r') >= 0
                        ? "\"" + v.replace("\"", "\"\"") + "\"" : v).collect(Collectors.joining(","));
    }

    private static void save(Path dir, String filename, List<String> rows) throws IOException {
        Files.write(dir.resolve(filename), rows, StandardCharsets.UTF_8, StandardOpenOption.CREATE_NEW,
                StandardOpenOption.WRITE);
    }

    private ExperimentEvidence() {}
}
