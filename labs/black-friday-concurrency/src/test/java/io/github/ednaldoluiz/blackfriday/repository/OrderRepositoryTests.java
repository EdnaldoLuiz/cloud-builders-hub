package io.github.ednaldoluiz.blackfriday.repository;

import io.github.ednaldoluiz.blackfriday.model.Order;
import java.time.Instant;
import java.util.List;
import java.util.Map;
import java.util.UUID;
import org.junit.jupiter.api.AfterEach;
import org.junit.jupiter.api.BeforeEach;
import org.junit.jupiter.api.Test;
import org.junit.jupiter.api.condition.EnabledIfEnvironmentVariable;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.boot.test.context.SpringBootTest;
import org.springframework.test.context.ActiveProfiles;
import software.amazon.awssdk.services.dynamodb.DynamoDbClient;
import software.amazon.awssdk.services.dynamodb.model.AttributeValue;
import software.amazon.awssdk.services.dynamodb.model.ConditionalCheckFailedException;

import static org.junit.jupiter.api.Assertions.assertEquals;
import static org.junit.jupiter.api.Assertions.assertThrows;
import static org.junit.jupiter.api.Assertions.assertTrue;

@SpringBootTest(webEnvironment = SpringBootTest.WebEnvironment.NONE)
@ActiveProfiles("local")
@EnabledIfEnvironmentVariable(named = "RUN_DYNAMODB_LOCAL_TESTS", matches = "true")
class OrderRepositoryTests {

    @Autowired
    private OrderRepository repository;

    @Autowired
    private DynamoDbClient dynamoDb;

    private Order first;
    private Order second;

    @BeforeEach
    void setUp() {
        String productId = "test-product-" + UUID.randomUUID();
        first = new Order("test-order-" + UUID.randomUUID(), productId,
                Instant.parse("2026-01-01T12:00:00Z"));
        second = new Order("test-order-" + UUID.randomUUID(), productId,
                Instant.parse("2026-01-01T12:01:00Z"));
    }

    @AfterEach
    void tearDown() {
        for (Order order : List.of(first, second)) {
            dynamoDb.deleteItem(request -> request
                    .tableName("Orders")
                    .key(orderKey(order.orderId())));
        }
    }

    @Test
    void persistsOrder() {
        repository.save(first);

        assertStored(first);
    }

    @Test
    void rejectsDuplicateOrderIdWithoutOverwritingOriginal() {
        repository.save(first);
        Order duplicate = new Order(first.orderId(), second.productId(),
                second.createdAt());

        assertThrows(ConditionalCheckFailedException.class,
                () -> repository.save(duplicate));

        assertStored(first);
    }

    @Test
    void listsPersistedOrders() {
        repository.save(first);
        repository.save(second);

        var orders = repository.findAll();
        assertTrue(orders.contains(first));
        assertTrue(orders.contains(second));
    }

    private void assertStored(Order expected) {
        var item = dynamoDb.getItem(request -> request
                .tableName("Orders")
                .key(orderKey(expected.orderId()))
                .consistentRead(true)).item();

        assertEquals(Map.of(
                "orderId", string(expected.orderId()),
                "productId", string(expected.productId()),
                "createdAt", string(expected.createdAt().toString())), item);
    }

    private Map<String, AttributeValue> orderKey(String orderId) {
        return Map.of("orderId", string(orderId));
    }

    private AttributeValue string(String value) {
        return AttributeValue.builder().s(value).build();
    }
}
