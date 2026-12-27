package io.github.ednaldoluiz.paymentapi.payment;

import java.net.URI;
import java.net.http.HttpClient;
import java.net.http.HttpRequest;
import java.net.http.HttpResponse;
import java.time.Duration;
import java.util.List;
import java.util.Map;
import java.util.concurrent.Executors;
import java.util.concurrent.TimeUnit;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.beans.factory.annotation.Value;
import org.springframework.boot.test.web.server.LocalServerPort;
import software.amazon.awssdk.services.dynamodb.DynamoDbClient;
import software.amazon.awssdk.services.dynamodb.model.AttributeValue;
import software.amazon.awssdk.services.dynamodb.model.ScanResponse;
import software.amazon.awssdk.services.dynamodb.model.Select;

abstract class LocalPaymentIntegrationSupport {

    @LocalServerPort
    private int port;
    @Autowired
    protected PaymentChargeRepository charges;
    @Autowired
    private DynamoDbClient dynamoDb;
    @Autowired
    private LocalPaymentRaceConfiguration.RaceGate gate;
    @Value("${lab.dynamodb.table-name}")
    private String chargeTable;

    protected HttpResponse<String> pay(HttpClient client, String key, long amount) throws Exception {
        return client.send(HttpRequest.newBuilder(URI.create("http://127.0.0.1:" + port + "/api/payments"))
                        .timeout(Duration.ofSeconds(20))
                        .header("Content-Type", "application/json")
                        .header("Idempotency-Key", key)
                        .POST(HttpRequest.BodyPublishers.ofString(
                                "{\"amountMinor\":" + amount + ",\"currency\":\"USD\"}"))
                        .build(),
                HttpResponse.BodyHandlers.ofString());
    }

    protected List<HttpResponse<String>> race(String key) throws Exception {
        gate.arm(key);
        try (var executor = Executors.newFixedThreadPool(2);
             var client = HttpClient.newHttpClient()) {
            var a = executor.submit(() -> pay(client, key, 4990));
            var b = executor.submit(() -> pay(client, key, 4990));
            return List.of(a.get(25, TimeUnit.SECONDS), b.get(25, TimeUnit.SECONDS));
        } finally {
            gate.disarm(key);
        }
    }

    protected String location(HttpResponse<String> response) {
        return response.headers().firstValue("Location").orElseThrow();
    }

    protected int countCharges(String key) {
        return dynamoDb.scanPaginator(r -> r.tableName(chargeTable).consistentRead(true)
                        .filterExpression("#key = :key")
                        .expressionAttributeNames(Map.of("#key", "intentKey"))
                        .expressionAttributeValues(Map.of(":key", AttributeValue.fromS(key)))
                        .select(Select.COUNT))
                .stream().mapToInt(ScanResponse::count).sum();
    }
}
