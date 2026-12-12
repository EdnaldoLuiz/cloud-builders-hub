package io.github.ednaldoluiz.blackfriday.repository;

import io.github.ednaldoluiz.blackfriday.model.Product;
import io.github.ednaldoluiz.blackfriday.exception.OutOfStockException;
import io.github.ednaldoluiz.blackfriday.exception.ProductNotFoundException;
import java.util.List;
import java.util.Map;
import java.util.Optional;
import io.github.ednaldoluiz.blackfriday.config.LabResources;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.stereotype.Repository;
import software.amazon.awssdk.services.dynamodb.DynamoDbClient;
import software.amazon.awssdk.services.dynamodb.model.AttributeValue;
import software.amazon.awssdk.services.dynamodb.model.ConditionalCheckFailedException;
import software.amazon.awssdk.services.dynamodb.model.ReturnValuesOnConditionCheckFailure;

@Repository
public class ProductRepository {

    private final DynamoDbClient dynamoDb;

    private final String tableName;

    /** Convenience constructor for direct local test fixtures. */
    public ProductRepository(DynamoDbClient dynamoDb) {
        this(dynamoDb, LabResources.local());
    }

    @Autowired
    public ProductRepository(DynamoDbClient dynamoDb, LabResources resources) {
        this.dynamoDb = dynamoDb;
        this.tableName = resources.productsTable();
    }

    public Optional<Product> findById(String productId) {
        var response = dynamoDb.getItem(request -> request
                .tableName(tableName)
                .key(productKey(productId))
                .consistentRead(true));

        if (response.item().isEmpty()) {
            return Optional.empty();
        }

        return Optional.of(toProduct(response.item()));
    }

    public List<Product> findAll() {
        return dynamoDb.scanPaginator(request -> request
                        .tableName(tableName)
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
                .tableName(tableName)
                .key(productKey(productId))
                .updateExpression("SET #stock = :stock")
                .conditionExpression("attribute_exists(productId)")
                .expressionAttributeNames(Map.of("#stock", "stock"))
                .expressionAttributeValues(Map.of(
                        ":stock", AttributeValue.builder()
                                .n(Integer.toString(stock)).build())));
    }

    /**
     * Atomically decrements the current stock only if the product exists and
     * has a unit available. No application-side read-modify-write or lock.
     */
    public void decrementStockIfAvailable(String productId) {
        try {
            dynamoDb.updateItem(request -> request
                    .tableName(tableName)
                    .key(productKey(productId))
                    .updateExpression("SET #stock = #stock - :one")
                    .conditionExpression("attribute_exists(productId) AND #stock > :zero")
                    .expressionAttributeNames(Map.of("#stock", "stock"))
                    .expressionAttributeValues(Map.of(
                            ":one", AttributeValue.builder().n("1").build(),
                            ":zero", AttributeValue.builder().n("0").build()))
                    .returnValuesOnConditionCheckFailure(ReturnValuesOnConditionCheckFailure.ALL_OLD));
        } catch (ConditionalCheckFailedException exception) {
            // Classify the state at the failed condition, not a later read.
            if (exception.item().isEmpty()) {
                throw new ProductNotFoundException(productId);
            }
            var stock = exception.item().get("stock");
            if (stock != null && stock.n() != null && Integer.parseInt(stock.n()) <= 0) {
                throw new OutOfStockException(productId);
            }
            // Invalid item state is a technical failure, not depleted stock.
            throw exception;
        }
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
