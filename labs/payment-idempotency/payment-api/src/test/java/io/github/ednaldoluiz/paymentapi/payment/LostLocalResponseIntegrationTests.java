package io.github.ednaldoluiz.paymentapi.payment;

import java.net.URI;
import java.net.http.*;
import java.time.Duration;
import java.util.UUID;
import org.junit.jupiter.api.Test;
import org.junit.jupiter.api.condition.EnabledIfEnvironmentVariable;
import org.springframework.boot.test.context.SpringBootTest;
import org.springframework.boot.test.web.server.LocalServerPort;
import org.springframework.context.annotation.Import;
import org.springframework.test.context.ActiveProfiles;

import static org.junit.jupiter.api.Assertions.*;

@SpringBootTest(webEnvironment = SpringBootTest.WebEnvironment.RANDOM_PORT, properties = {
        "lab.payment.strategy=atomic", "lab.faults.enabled=true"})
@ActiveProfiles("local")
@Import(LocalPaymentRaceConfiguration.class)
@EnabledIfEnvironmentVariable(named = "RUN_DYNAMODB_LOCAL_TESTS", matches = "true")
class LostLocalResponseIntegrationTests extends LocalPaymentIntegrationSupport {
    @LocalServerPort private int port;

    @Test
    void clientTimesOutAfterCommitThenRecoversOriginalCharge() throws Exception {
        String key = UUID.randomUUID().toString();
        try (var client = HttpClient.newHttpClient()) {
            var request = HttpRequest.newBuilder(URI.create("http://127.0.0.1:" + port + "/api/payments"))
                    .timeout(Duration.ofSeconds(2))
                    .header("Content-Type", "application/json")
                    .header("Idempotency-Key", key)
                    .header("X-Lab-Fault", "after-local-commit")
                    .POST(HttpRequest.BodyPublishers.ofString("{\"amountMinor\":4990,\"currency\":\"USD\"}"))
                    .build();
            assertThrows(HttpTimeoutException.class,
                    () -> client.send(request, HttpResponse.BodyHandlers.ofString()));
            assertEquals(1, countCharges(key)); // prove commit occurred before client timeout
            var recovered = pay(client, key, 4990);
            assertEquals(201, recovered.statusCode());
            assertEquals(1, countCharges(key));
        }
    }
}
