package io.github.ednaldoluiz.blackfriday.experiments;

import java.io.IOException;
import java.net.ProxySelector;
import java.net.URI;
import java.net.http.HttpClient;
import java.net.http.HttpRequest;
import java.net.http.HttpResponse;
import java.time.Duration;
import java.time.Instant;
import java.util.ArrayList;
import java.util.HashSet;
import java.util.List;
import java.util.Set;
import java.util.concurrent.CountDownLatch;
import java.util.concurrent.Executors;
import java.util.concurrent.Future;
import java.util.concurrent.TimeUnit;
import tools.jackson.core.JacksonException;
import tools.jackson.databind.JsonNode;
import tools.jackson.databind.json.JsonMapper;

/** Test-side HTTP workload; never packaged in the application JAR. */
final class ConcurrentPurchaseRunner {

    static final String PRODUCT = "headphone-001";
    private static final Set<String> STRATEGIES =
            Set.of("naive", "local-lock", "conditional", "transactional");
    private static final Duration REQUEST_TIMEOUT = Duration.ofSeconds(15);
    private static final JsonMapper JSON = JsonMapper.builder().build();

    record Config(String strategy, int attempts, List<Integer> ports) {
        Config {
            ports = List.copyOf(ports);
            if (!STRATEGIES.contains(strategy) || attempts < 1 || attempts > 100
                    || ports.isEmpty() || ports.size() > 2 || attempts < ports.size()
                    || new HashSet<>(ports).size() != ports.size()
                    || ports.stream().anyMatch(p -> p < 1 || p > 65535)) {
                throw new IllegalArgumentException("Use a known strategy, 1–100 attempts and 1–2 distinct local ports");
            }
        }

        URI endpoint(int port, String path) {
            return URI.create("http://127.0.0.1:" + port + path);
        }
    }

    enum Outcome { CONFIRMED, OUT_OF_STOCK, TECHNICAL_FAILURE }

    record Attempt(int number, int port, Outcome outcome, Integer status,
                   String orderId, String detail) {}

    record Run(String strategy, Instant startedAt, List<Attempt> attempts) {
        Run {
            attempts = List.copyOf(attempts);
        }

        long count(Outcome outcome) {
            return attempts.stream().filter(a -> a.outcome() == outcome).count();
        }

        void print() {
            System.out.printf("Workload: strategy=%s product=%s startedAt=%s%n", strategy, PRODUCT, startedAt);
            for (Attempt a : attempts) {
                System.out.printf("attempt=%d port=%d outcome=%s status=%s orderId=%s detail=%s%n",
                        a.number(), a.port(), a.outcome(), a.status(), a.orderId(), a.detail());
            }
            System.out.printf("Attempts=%d Confirmed=%d OutOfStock=%d TechnicalFailures=%d%n",
                    attempts.size(), count(Outcome.CONFIRMED), count(Outcome.OUT_OF_STOCK),
                    count(Outcome.TECHNICAL_FAILURE));
            System.out.println("HTTP outcomes only. Inspect persisted state separately after all writers settle.");
        }
    }

    Run execute(Config config) throws Exception {
        // No proxy or redirects. Do not accept arbitrary target URLs.
        var client = HttpClient.newBuilder().connectTimeout(Duration.ofSeconds(3))
                .proxy(ProxySelector.of(null)).followRedirects(HttpClient.Redirect.NEVER)
                .version(HttpClient.Version.HTTP_1_1).build();
        var workers = Executors.newVirtualThreadPerTaskExecutor();
        var ready = new CountDownLatch(config.attempts());
        var start = new CountDownLatch(1);
        var futures = new ArrayList<Future<Attempt>>();
        try {
            for (int port : config.ports()) {
                verifyStrategy(client, config, port);
            }
            for (int i = 0; i < config.attempts(); i++) {
                int number = i + 1;
                int port = config.ports().get(i % config.ports().size());
                futures.add(workers.submit(() -> {
                    ready.countDown();
                    if (!start.await(10, TimeUnit.SECONDS)) {
                        throw new IllegalStateException("Start gate timed out");
                    }
                    return purchase(client, config, number, port);
                }));
            }
            if (!ready.await(10, TimeUnit.SECONDS)) {
                throw new IllegalStateException("Not all purchase callers were ready");
            }

            Instant startedAt = Instant.now();
            long deadline = System.nanoTime() + TimeUnit.SECONDS.toNanos(30);
            start.countDown();
            var results = new ArrayList<Attempt>();
            for (var future : futures) {
                results.add(future.get(Math.max(0, deadline - System.nanoTime()), TimeUnit.NANOSECONDS));
            }
            return new Run(config.strategy(), startedAt, results);
        } finally {
            // Do not open the start gate on a failed readiness check.
            for (var future : futures) {
                if (!future.isDone()) {
                    future.cancel(true);
                }
            }
            workers.shutdownNow();
            client.shutdownNow();
            if (!workers.awaitTermination(5, TimeUnit.SECONDS)
                    || !client.awaitTermination(Duration.ofSeconds(5))) {
                throw new IllegalStateException("Client cleanup incomplete; stop servers before resetting data");
            }
        }
    }

    private void verifyStrategy(HttpClient client, Config config, int port) throws Exception {
        var request = HttpRequest.newBuilder(config.endpoint(port, "/api/lab/info"))
                .timeout(REQUEST_TIMEOUT).GET().build();
        // Bound the entire response, not only connection/headers.
        var pending = client.sendAsync(request, HttpResponse.BodyHandlers.ofString());
        HttpResponse<String> response;
        try {
            response = pending.get(10, TimeUnit.SECONDS);
        } finally {
            if (!pending.isDone()) {
                pending.cancel(true);
            }
        }
        if (response.statusCode() != 200
                || !config.strategy().equals(field(parse(response.body()), "strategy"))) {
            throw new IllegalStateException("Strategy preflight failed on port " + port + "; no purchases sent");
        }
    }

    private Attempt purchase(HttpClient client, Config config, int number, int port)
            throws InterruptedException {
        var request = HttpRequest.newBuilder(config.endpoint(port, "/api/orders"))
                .timeout(REQUEST_TIMEOUT).header("Content-Type", "application/json")
                .POST(HttpRequest.BodyPublishers.ofString("{\"productId\":\"headphone-001\"}")).build();
        try {
            var response = client.send(request, HttpResponse.BodyHandlers.ofString());
            return classify(number, port, response.statusCode(), response.body());
        } catch (IOException exception) {
            return new Attempt(number, port, Outcome.TECHNICAL_FAILURE, null, null,
                    exception.getClass().getSimpleName() + ": outcome unknown");
        }
    }

    static Attempt classify(int number, int port, int status, String body) {
        JsonNode json = parse(body);
        String orderId = field(json, "orderId");
        String code = field(json, "code");
        if (status == 201 && !orderId.isBlank() && PRODUCT.equals(field(json, "productId"))) {
            return new Attempt(number, port, Outcome.CONFIRMED, status, orderId, "created");
        }
        if (status == 409 && "OUT_OF_STOCK".equals(code)) {
            return new Attempt(number, port, Outcome.OUT_OF_STOCK, status, null, code);
        }
        return new Attempt(number, port, Outcome.TECHNICAL_FAILURE, status, null,
                code.isBlank() ? "unexpected response; outcome unknown" : code);
    }

    private static JsonNode parse(String body) {
        try {
            return JSON.readTree(body);
        } catch (JacksonException exception) {
            return null;
        }
    }

    private static String field(JsonNode node, String name) {
        return node == null ? "" : node.path(name).stringValue("");
    }
}
