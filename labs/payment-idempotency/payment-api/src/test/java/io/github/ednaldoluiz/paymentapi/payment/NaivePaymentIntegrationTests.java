package io.github.ednaldoluiz.paymentapi.payment;

import java.net.URI;
import java.net.http.HttpClient;
import java.net.http.HttpRequest;
import java.net.http.HttpResponse;
import java.util.Map;
import java.util.UUID;
import org.junit.jupiter.api.Test;
import org.junit.jupiter.api.condition.EnabledIfEnvironmentVariable;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.beans.factory.annotation.Value;
import org.springframework.boot.test.context.SpringBootTest;
import org.springframework.boot.test.web.server.LocalServerPort;
import org.springframework.test.context.ActiveProfiles;
import software.amazon.awssdk.services.dynamodb.DynamoDbClient;
import software.amazon.awssdk.services.dynamodb.model.AttributeValue;
import software.amazon.awssdk.services.dynamodb.model.ScanResponse;
import software.amazon.awssdk.services.dynamodb.model.Select;

import static org.junit.jupiter.api.Assertions.*;

@SpringBootTest(webEnvironment = SpringBootTest.WebEnvironment.RANDOM_PORT,
        properties = "lab.payment.strategy=naive")
@ActiveProfiles("local")
@EnabledIfEnvironmentVariable(named = "RUN_DYNAMODB_LOCAL_TESTS", matches = "true")
class NaivePaymentIntegrationTests {

    @LocalServerPort
    private int port;

    @Autowired
    private PaymentChargeRepository charges;

    @Autowired
    private DynamoDbClient dynamoDb;

    @Value("${lab.dynamodb.table-name}")
    private String tableName;

    @Test
    void sameIntentCreatesTwoPersistedChargesInNaiveBaseline() throws Exception {
        String key = UUID.randomUUID().toString();
        try (var client = HttpClient.newHttpClient()) {
            var first = pay(client, key, 4990);
            var second = pay(client, key, 4990);
            assertEquals(201, first.statusCode());
            assertEquals(201, second.statusCode());

            String firstLocation = first.headers().firstValue("Location").orElseThrow();
            String secondLocation = second.headers().firstValue("Location").orElseThrow();
            assertNotEquals(firstLocation, secondLocation);

            var firstCharge = charges.findById(chargeId(firstLocation)).orElseThrow();
            var secondCharge = charges.findById(chargeId(secondLocation)).orElseThrow();
            assertEquals(key, firstCharge.intentKey());
            assertEquals(key, secondCharge.intentKey());
            assertEquals(4990L, firstCharge.amountMinor());
            assertEquals(4990L, secondCharge.amountMinor());
            assertEquals("USD", firstCharge.currency());
            assertEquals("USD", secondCharge.currency());
            assertEquals(2, countCharges(key));

            var get = client.send(HttpRequest.newBuilder(base().resolve(firstLocation)).GET().build(),
                    HttpResponse.BodyHandlers.ofString());
            assertEquals(200, get.statusCode());
            assertTrue(get.body().contains(firstCharge.chargeId()));
        }
    }

    @Test
    void rejectsInvalidAmountWithoutPersistingCharge() throws Exception {
        String key = UUID.randomUUID().toString();
        try (var client = HttpClient.newHttpClient()) {
            assertEquals(400, pay(client, key, 0).statusCode());
            assertEquals(0, countCharges(key));
        }
    }

    private HttpResponse<String> pay(HttpClient client, String key, long amount) throws Exception {
        return client.send(HttpRequest.newBuilder(base().resolve("/api/payments"))
                .header("Content-Type", "application/json")
                .header("Idempotency-Key", key)
                .POST(HttpRequest.BodyPublishers.ofString(
                        "{\"amountMinor\":" + amount + ",\"currency\":\"USD\"}"))
                .build(), HttpResponse.BodyHandlers.ofString());
    }

    private URI base() {
        return URI.create("http://127.0.0.1:" + port);
    }

    private String chargeId(String location) {
        return location.substring(location.lastIndexOf('/') + 1);
    }

    private int countCharges(String key) {
        return dynamoDb.scanPaginator(request -> request
                        .tableName(tableName)
                        .consistentRead(true)
                        .filterExpression("#key = :key")
                        .expressionAttributeNames(Map.of("#key", "intentKey"))
                        .expressionAttributeValues(Map.of(":key", AttributeValue.fromS(key)))
                        .select(Select.COUNT))
                .stream().mapToInt(ScanResponse::count).sum();
    }
}
