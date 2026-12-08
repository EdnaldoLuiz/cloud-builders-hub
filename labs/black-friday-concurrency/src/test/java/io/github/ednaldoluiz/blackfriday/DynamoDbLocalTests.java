package io.github.ednaldoluiz.blackfriday;

import java.time.Instant;
import java.util.Map;
import java.util.UUID;
import org.junit.jupiter.api.Test;
import org.junit.jupiter.api.condition.EnabledIfEnvironmentVariable;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.boot.test.context.SpringBootTest;
import org.springframework.test.context.ActiveProfiles;
import software.amazon.awssdk.services.dynamodb.DynamoDbClient;
import software.amazon.awssdk.services.dynamodb.model.AttributeValue;
import software.amazon.awssdk.services.dynamodb.model.KeyType;
import software.amazon.awssdk.services.dynamodb.model.ScalarAttributeType;

import static org.junit.jupiter.api.Assertions.*;

@SpringBootTest(webEnvironment = SpringBootTest.WebEnvironment.NONE)
@ActiveProfiles("local")
@EnabledIfEnvironmentVariable(named = "RUN_DYNAMODB_LOCAL_TESTS", matches = "true")
class DynamoDbLocalTests {

    @Autowired
    private DynamoDbClient dynamoDb;

    @Test
    void verifiesTablesSeedAndOrderRoundTrip() {
        assertPartitionKey("Products", "productId");
        assertPartitionKey("Orders", "orderId");

        var product = dynamoDb.getItem(request -> request
                .tableName("Products")
                .key(Map.of("productId", string("headphone-001")))
                .consistentRead(true)).item();

        assertFalse(product.isEmpty(), "Run the local database setup first");
        assertEquals("Headphones", product.get("name").s());
        assertEquals("1", product.get("stock").n(), "Use a fresh lab dataset");

        String orderId = "integration-" + UUID.randomUUID();
        Map<String, AttributeValue> key = Map.of("orderId", string(orderId));
        Map<String, AttributeValue> order = Map.of(
                "orderId", string(orderId),
                "productId", string("headphone-001"),
                "createdAt", string(Instant.now().toString()));

        dynamoDb.putItem(request -> request
                .tableName("Orders")
                .item(order)
                .conditionExpression("attribute_not_exists(orderId)"));

        try {
            var stored = dynamoDb.getItem(request -> request
                    .tableName("Orders").key(key).consistentRead(true)).item();
            assertEquals(order, stored);
        } finally {
            dynamoDb.deleteItem(request -> request.tableName("Orders").key(key));
        }

        assertTrue(dynamoDb.getItem(request -> request
                .tableName("Orders").key(key).consistentRead(true)).item().isEmpty());
    }

    private void assertPartitionKey(String tableName, String keyName) {
        var table = dynamoDb.describeTable(request -> request.tableName(tableName)).table();
        assertEquals(1, table.keySchema().size());
        assertEquals(keyName, table.keySchema().getFirst().attributeName());
        assertEquals(KeyType.HASH, table.keySchema().getFirst().keyType());
        assertEquals(1, table.attributeDefinitions().size());
        assertEquals(keyName, table.attributeDefinitions().getFirst().attributeName());
        assertEquals(ScalarAttributeType.S, table.attributeDefinitions().getFirst().attributeType());
    }

    private AttributeValue string(String value) {
        return AttributeValue.builder().s(value).build();
    }
}
