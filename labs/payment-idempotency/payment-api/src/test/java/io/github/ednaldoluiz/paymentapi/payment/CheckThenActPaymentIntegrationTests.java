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
        properties = "lab.payment.strategy=check-then-act")
@ActiveProfiles("local")
@Import(LocalPaymentRaceConfiguration.class)
@EnabledIfEnvironmentVariable(named = "RUN_DYNAMODB_LOCAL_TESTS", matches = "true")
class CheckThenActPaymentIntegrationTests extends LocalPaymentIntegrationSupport {

    @Test
    void preventsSequentialDuplication() throws Exception {
        String key = UUID.randomUUID().toString();
        try (var client = HttpClient.newHttpClient()) {
            var first = pay(client, key, 4990);
            var second = pay(client, key, 4990);
            assertEquals(201, first.statusCode());
            assertEquals(201, second.statusCode());
            assertEquals(location(first), location(second));
            assertEquals(1, countCharges(key));
        }
    }

    @Test
    void bothCallersObserveMissingKeyAndDuplicateTheCharge() throws Exception {
        String key = UUID.randomUUID().toString();
        var responses = race(key);
        assertEquals(201, responses.get(0).statusCode());
        assertEquals(201, responses.get(1).statusCode());
        assertNotEquals(location(responses.get(0)), location(responses.get(1)));
        assertEquals(2, countCharges(key));
    }
}
