package io.github.ednaldoluiz.blackfriday.repository;

import io.github.ednaldoluiz.blackfriday.model.Product;
import java.util.List;
import java.util.Map;
import java.util.Optional;
import org.springframework.stereotype.Repository;
import software.amazon.awssdk.services.dynamodb.DynamoDbClient;
import software.amazon.awssdk.services.dynamodb.model.AttributeValue;

@Repository
public class ProductRepository {

    private static final String TABLE_NAME = "Products";

    private final DynamoDbClient dynamoDb;

    public ProductRepository(DynamoDbClient dynamoDb) {
        this.dynamoDb = dynamoDb;
    }

    public Optional<Product> findById(String productId) {
        var response = dynamoDb.getItem(request -> request
                .tableName(TABLE_NAME)
                .key(productKey(productId))
                .consistentRead(true));

        if (response.item().isEmpty()) {
            return Optional.empty();
        }

        return Optional.of(toProduct(response.item()));
    }

    public List<Product> findAll() {
        return dynamoDb.scanPaginator(request -> request
                        .tableName(TABLE_NAME)
                        .consistentRead(true))
                .items()
                .stream()
                .map(this::toProduct)
                .toList();
    }

    /**
     * Sets an absolute stock value. Intentionally does not protect against
     * concurrent read-modify-write operations in the baseline experiment.
     */
    public void updateStock(String productId, int stock) {
        dynamoDb.updateItem(request -> request
                .tableName(TABLE_NAME)
                .key(productKey(productId))
                .updateExpression("SET #stock = :stock")
                .conditionExpression("attribute_exists(productId)")
                .expressionAttributeNames(Map.of("#stock", "stock"))
                .expressionAttributeValues(Map.of(
                        ":stock", AttributeValue.builder()
                                .n(Integer.toString(stock)).build())));
    }

    private Map<String, AttributeValue> productKey(String productId) {
        return Map.of("productId", AttributeValue.builder().s(productId).build());
    }

    private Product toProduct(Map<String, AttributeValue> item) {
        return new Product(
                item.get("productId").s(),
                item.get("name").s(),
                Integer.parseInt(item.get("stock").n()));
    }
}
