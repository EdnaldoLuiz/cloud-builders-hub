package io.github.ednaldoluiz.blackfriday.repository;

import io.github.ednaldoluiz.blackfriday.model.Order;
import java.time.Instant;
import java.util.List;
import java.util.Map;
import io.github.ednaldoluiz.blackfriday.config.LabResources;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.stereotype.Repository;
import software.amazon.awssdk.services.dynamodb.DynamoDbClient;
import software.amazon.awssdk.services.dynamodb.model.AttributeValue;

@Repository
public class OrderRepository {

    private final DynamoDbClient dynamoDb;

    private final String tableName;

    /** Convenience constructor for direct local test fixtures. */
    public OrderRepository(DynamoDbClient dynamoDb) {
        this(dynamoDb, LabResources.local());
    }

    @Autowired
    public OrderRepository(DynamoDbClient dynamoDb, LabResources resources) {
        this.dynamoDb = dynamoDb;
        this.tableName = resources.ordersTable();
    }

    public void save(Order order) {
        dynamoDb.putItem(request -> request
                .tableName(tableName)
                .item(toItem(order))
                .conditionExpression("attribute_not_exists(orderId)"));
    }

    public List<Order> findAll() {
        return dynamoDb.scanPaginator(request -> request
                        .tableName(tableName)
                        .consistentRead(true))
                .items()
                .stream()
                .map(this::toOrder)
                .toList();
    }

    private Map<String, AttributeValue> toItem(Order order) {
        return Map.of(
                "orderId", AttributeValue.builder().s(order.orderId()).build(),
                "productId", AttributeValue.builder().s(order.productId()).build(),
                "createdAt", AttributeValue.builder().s(order.createdAt().toString()).build());
    }

    private Order toOrder(Map<String, AttributeValue> item) {
        return new Order(
                item.get("orderId").s(),
                item.get("productId").s(),
                Instant.parse(item.get("createdAt").s()));
    }
}
