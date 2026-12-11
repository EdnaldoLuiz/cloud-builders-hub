package io.github.ednaldoluiz.blackfriday.experiments;

import com.sun.net.httpserver.HttpExchange;
import com.sun.net.httpserver.HttpServer;
import java.io.IOException;
import java.net.InetSocketAddress;
import java.nio.charset.StandardCharsets;
import java.util.List;
import java.util.concurrent.CountDownLatch;
import java.util.concurrent.TimeUnit;
import java.util.concurrent.atomic.AtomicInteger;
import org.junit.jupiter.api.Test;

import static io.github.ednaldoluiz.blackfriday.experiments.ConcurrentPurchaseRunner.Outcome.*;
import static org.junit.jupiter.api.Assertions.*;

class ConcurrentPurchaseRunnerTests {

    @Test
    void rejectsInvalidConfiguration() {
        assertThrows(IllegalArgumentException.class, () -> config("invalid", 2, 8080));
        assertThrows(IllegalArgumentException.class, () -> config("naive", 0, 8080));
        assertThrows(IllegalArgumentException.class, () -> config("naive", 101, 8080));
        assertThrows(IllegalArgumentException.class, () -> config("naive", 2, 8080, 8080));
        assertThrows(IllegalArgumentException.class, () -> config("naive", 1, 8080, 8081));
        assertThrows(IllegalArgumentException.class, () -> config("naive", 2, 0));
        assertThrows(IllegalArgumentException.class, () -> config("naive", 2));
        assertThrows(IllegalArgumentException.class, () -> config("naive", 3, 8080, 8081, 8082));
    }

    @Test
    void recognizesValidCreatedOrder() {
        var a = ConcurrentPurchaseRunner.classify(1, 8080, 201,
                "{\"orderId\":\"order-1\",\"productId\":\"headphone-001\"}");
        assertEquals(CONFIRMED, a.outcome());
        assertEquals("order-1", a.orderId());
    }

    @Test
    void recognizesOnlyExplicitStockRejection() {
        assertEquals(OUT_OF_STOCK, ConcurrentPurchaseRunner.classify(1, 8080, 409,
                "{\"code\":\"OUT_OF_STOCK\"}").outcome());
        assertEquals(TECHNICAL_FAILURE, ConcurrentPurchaseRunner.classify(1, 8080, 409,
                "{\"code\":\"OTHER_CONFLICT\"}").outcome());
    }

    @Test
    void technicalResponsesAreNotInventoryRejections() {
        for (int status : new int[]{400, 404, 500, 503, 200, 302}) {
            assertEquals(TECHNICAL_FAILURE, ConcurrentPurchaseRunner.classify(1, 8080, status,
                    "{\"code\":\"OUT_OF_STOCK\"}").outcome());
        }
    }

    @Test
    void malformedOrInvalidCreationIsTechnicalFailure() {
        for (String body : List.of("not json", "", "null", "{}", "{\"orderId\":\"x\"}",
                "{\"orderId\":42,\"productId\":\"headphone-001\"}",
                "{\"orderId\":\"x\",\"productId\":\"other\"}")) {
            assertEquals(TECHNICAL_FAILURE,
                    ConcurrentPurchaseRunner.classify(1, 8080, 201, body).outcome());
        }
    }

    @Test
    void distributesConcurrentRequestsAcrossTwoServers() throws Exception {
        var arrivals = new CountDownLatch(2);
        var firstPosts = new AtomicInteger();
        var secondPosts = new AtomicInteger();
        HttpServer first = server("transactional", firstPosts, arrivals, true);
        HttpServer second = server("transactional", secondPosts, arrivals, false);
        try {
            var run = new ConcurrentPurchaseRunner().execute(config("transactional", 2,
                    first.getAddress().getPort(), second.getAddress().getPort()));
            assertEquals(0, arrivals.getCount());
            assertEquals(1, firstPosts.get());
            assertEquals(1, secondPosts.get());
            assertEquals(2, run.attempts().size());
            assertEquals(1, run.count(CONFIRMED));
            assertEquals(1, run.count(OUT_OF_STOCK));
            assertEquals(0, run.count(TECHNICAL_FAILURE));
            assertEquals(first.getAddress().getPort(), run.attempts().get(0).port());
            assertEquals(second.getAddress().getPort(), run.attempts().get(1).port());
        } finally {
            first.stop(0);
            second.stop(0);
        }
    }

    @Test
    void mismatchedSecondStrategyPreventsAllPurchases() throws Exception {
        var posts = new AtomicInteger();
        var arrivals = new CountDownLatch(0);
        HttpServer first = server("naive", posts, arrivals, true);
        HttpServer second = server("local-lock", posts, arrivals, false);
        try {
            assertThrows(IllegalStateException.class, () -> new ConcurrentPurchaseRunner().execute(
                    config("naive", 2, first.getAddress().getPort(), second.getAddress().getPort())));
            assertEquals(0, posts.get());
        } finally {
            first.stop(0);
            second.stop(0);
        }
    }

    @Test
    void singleServerCanReturnTechnicalFailure() throws Exception {
        HttpServer server = HttpServer.create(new InetSocketAddress("127.0.0.1", 0), 0);
        server.createContext("/api/lab/info", x -> respond(x, 200, "{\"strategy\":\"conditional\"}"));
        server.createContext("/api/orders", x -> respond(x, 503, "{\"code\":\"SERVICE_UNAVAILABLE\"}"));
        server.start();
        try {
            var run = new ConcurrentPurchaseRunner().execute(config("conditional", 1, server.getAddress().getPort()));
            assertEquals(1, run.count(TECHNICAL_FAILURE));
            assertEquals(0, run.count(OUT_OF_STOCK));
            assertEquals(503, run.attempts().getFirst().status());
        } finally {
            server.stop(0);
        }
    }

    private static ConcurrentPurchaseRunner.Config config(String strategy, int attempts, Integer... ports) {
        return new ConcurrentPurchaseRunner.Config(strategy, attempts, List.of(ports));
    }

    private static HttpServer server(String strategy, AtomicInteger posts, CountDownLatch arrivals,
                                     boolean success) throws IOException {
        HttpServer server = HttpServer.create(new InetSocketAddress("127.0.0.1", 0), 0);
        server.createContext("/api/lab/info", x -> respond(x, 200, "{\"strategy\":\"" + strategy + "\"}"));
        server.createContext("/api/orders", x -> {
            posts.incrementAndGet();
            String body = new String(x.getRequestBody().readAllBytes(), StandardCharsets.UTF_8);
            if (!"POST".equals(x.getRequestMethod()) || !"{\"productId\":\"headphone-001\"}".equals(body)) {
                respond(x, 400, "{}");
                return;
            }
            arrivals.countDown();
            try {
                if (!arrivals.await(5, TimeUnit.SECONDS)) {
                    respond(x, 500, "{}");
                    return;
                }
            } catch (InterruptedException exception) {
                Thread.currentThread().interrupt();
                respond(x, 500, "{}");
                return;
            }
            if (success) {
                respond(x, 201, "{\"orderId\":\"order-1\",\"productId\":\"headphone-001\"}");
            } else {
                respond(x, 409, "{\"code\":\"OUT_OF_STOCK\"}");
            }
        });
        server.start();
        return server;
    }

    private static void respond(HttpExchange exchange, int status, String body) throws IOException {
        byte[] bytes = body.getBytes(StandardCharsets.UTF_8);
        exchange.getResponseHeaders().set("Content-Type", "application/json");
        try (exchange) {
            exchange.sendResponseHeaders(status, bytes.length);
            exchange.getResponseBody().write(bytes);
        }
    }
}
