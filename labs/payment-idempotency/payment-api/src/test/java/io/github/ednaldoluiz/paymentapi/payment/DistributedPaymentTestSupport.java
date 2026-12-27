package io.github.ednaldoluiz.paymentapi.payment;

import java.net.URI;
import java.net.http.HttpClient;
import java.net.http.HttpRequest;
import java.net.http.HttpResponse;
import java.time.Duration;
import java.util.Map;
import java.util.UUID;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.boot.test.web.server.LocalServerPort;
import software.amazon.awssdk.services.dynamodb.DynamoDbClient;
import software.amazon.awssdk.services.dynamodb.model.AttributeValue;
import software.amazon.awssdk.services.dynamodb.model.ScanResponse;
import software.amazon.awssdk.services.dynamodb.model.Select;

import static org.junit.jupiter.api.Assertions.*;

abstract class DistributedPaymentTestSupport {
    @LocalServerPort private int port;
    @Autowired private DynamoDbClient dynamoDb;
    @Autowired private ExternalIntentRepository intents;
    @Autowired private PaymentChargeRepository charges;

    protected void verifyRecovery(String fault, int initialProviderCharges, int finalProviderCharges) throws Exception {
        String key = UUID.randomUUID().toString();
        try (var client = HttpClient.newHttpClient()) {
            var failed = pay(client, key, fault, 4990);
            assertEquals(503, failed.statusCode());
            var pending = intents.find(key).orElseThrow();
            assertEquals("PENDING", pending.state());
            assertNull(pending.chargeId());
            assertEquals(initialProviderCharges, providerCharges(key));
            assertEquals(0, count("PaymentLabCharges", "intentKey", key));

            var recovered = pay(client, key, null, 4990);
            assertEquals(201, recovered.statusCode());
            var complete = intents.find(key).orElseThrow();
            assertEquals("SUCCEEDED", complete.state());
            assertEquals(pending.providerKey(), complete.providerKey());
            assertNotNull(complete.chargeId());
            assertEquals(4990L, charges.findById(complete.chargeId()).orElseThrow().amountMinor());
            assertEquals(finalProviderCharges, providerCharges(key));
            assertEquals(1, count("PaymentLabCharges", "intentKey", key));

            var replay = pay(client, key, null, 4990);
            assertEquals(201, replay.statusCode());
            assertEquals(recovered.body(), replay.body());
            assertEquals(finalProviderCharges, providerCharges(key));
            assertEquals(422, pay(client, key, null, 9990).statusCode());
            assertEquals(finalProviderCharges, providerCharges(key));
        }
    }

    private HttpResponse<String> pay(HttpClient client, String key, String fault, long amount) throws Exception {
        var r = HttpRequest.newBuilder(URI.create("http://127.0.0.1:" + port + "/api/payments"))
                .timeout(Duration.ofSeconds(10)).header("Content-Type", "application/json")
                .header("Idempotency-Key", key);
        if (fault != null) r.header("X-Lab-Fault", fault);
        return client.send(r.POST(HttpRequest.BodyPublishers.ofString(
                "{\"amountMinor\":" + amount + ",\"currency\":\"USD\"}")).build(),
                HttpResponse.BodyHandlers.ofString());
    }

    private int providerCharges(String operation) {
        return count("PaymentLabProviderCharges", "operationId", operation);
    }

    private int count(String table, String field, String key) {
        return dynamoDb.scanPaginator(r -> r.tableName(table).consistentRead(true)
                        .filterExpression("#key = :key")
                        .expressionAttributeNames(Map.of("#key", field))
                        .expressionAttributeValues(Map.of(":key", AttributeValue.fromS(key)))
                        .select(Select.COUNT))
                .stream().mapToInt(ScanResponse::count).sum();
    }
}
