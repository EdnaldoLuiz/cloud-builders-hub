package io.github.ednaldoluiz.paymentapi.payment;

import java.net.http.HttpClient;
import java.util.UUID;
import org.junit.jupiter.api.Test;
import org.junit.jupiter.api.condition.EnabledIfEnvironmentVariable;
import org.springframework.boot.test.context.SpringBootTest;
import org.springframework.context.annotation.Import;
import org.springframework.test.context.ActiveProfiles;

import static org.junit.jupiter.api.Assertions.*;

@SpringBootTest(webEnvironment = SpringBootTest.WebEnvironment.RANDOM_PORT,
        properties = "lab.payment.strategy=atomic")
@ActiveProfiles("local")
@Import(LocalPaymentRaceConfiguration.class)
@EnabledIfEnvironmentVariable(named = "RUN_DYNAMODB_LOCAL_TESTS", matches = "true")
class AtomicPaymentIntegrationTests extends LocalPaymentIntegrationSupport {

    @Test
    void replaysSequentialRequestWithoutCreatingAnotherCharge() throws Exception {
        String key = UUID.randomUUID().toString();
        try (var client = HttpClient.newHttpClient()) {
            var first = pay(client, key, 4990);
            var second = pay(client, key, 4990);
            assertEquals(201, first.statusCode());
            assertEquals(201, second.statusCode());
            assertEquals(location(first), location(second));
            assertEquals(first.body(), second.body());
            assertEquals(1, countCharges(key));
        }
    }

    @Test
    void concurrentRequestsProduceOnePersistedCharge() throws Exception {
        String key = UUID.randomUUID().toString();
        var responses = race(key);
        assertEquals(201, responses.get(0).statusCode());
        assertEquals(201, responses.get(1).statusCode());
        assertEquals(location(responses.get(0)), location(responses.get(1)));
        assertEquals(responses.get(0).body(), responses.get(1).body());
        assertEquals(1, countCharges(key));
    }

    @Test
    void rejectsSameKeyWithDifferentPayload() throws Exception {
        String key = UUID.randomUUID().toString();
        try (var client = HttpClient.newHttpClient()) {
            assertEquals(201, pay(client, key, 4990).statusCode());
            assertEquals(422, pay(client, key, 9990).statusCode());
            assertEquals(1, countCharges(key));
        }
    }

    @Test
    void differentKeysWithSamePayloadAreLegitimatePayments() throws Exception {
        String firstKey = UUID.randomUUID().toString();
        String secondKey = UUID.randomUUID().toString();
        try (var client = HttpClient.newHttpClient()) {
            var first = pay(client, firstKey, 4990);
            var second = pay(client, secondKey, 4990);
            assertEquals(201, first.statusCode());
            assertEquals(201, second.statusCode());
            assertNotEquals(location(first), location(second));
            assertEquals(1, countCharges(firstKey));
            assertEquals(1, countCharges(secondKey));
        }
    }
}
