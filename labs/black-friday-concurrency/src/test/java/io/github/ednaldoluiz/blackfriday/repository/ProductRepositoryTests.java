package io.github.ednaldoluiz.blackfriday.repository;

import io.github.ednaldoluiz.blackfriday.model.Product;
import io.github.ednaldoluiz.blackfriday.exception.OutOfStockException;
import io.github.ednaldoluiz.blackfriday.exception.ProductNotFoundException;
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
class ProductRepositoryTests {

    @Autowired
    private ProductRepository repository;

    @Autowired
    private DynamoDbClient dynamoDb;

    private String productId;
    private String missingProductId;

    @BeforeEach
    void setUp() {
        productId = "test-product-" + UUID.randomUUID();
        missingProductId = "test-missing-" + UUID.randomUUID();

        dynamoDb.putItem(request -> request
                .tableName("Products")
                .item(Map.of(
                        "productId", string(productId),
                        "name", string("Test product"),
                        "stock", AttributeValue.builder().n("5").build()))
                .conditionExpression("attribute_not_exists(productId)"));
    }

    @AfterEach
    void tearDown() {
        dynamoDb.deleteItem(request -> request
                .tableName("Products")
                .key(Map.of("productId", string(productId))));
        dynamoDb.deleteItem(request -> request
                .tableName("Products")
                .key(Map.of("productId", string(missingProductId))));
    }

    @Test
    void findsExistingProduct() {
        assertEquals(new Product(productId, "Test product", 5),
                repository.findById(productId).orElseThrow());
    }

    @Test
    void listsPersistedProductsIncludingSoldOutItems() {
        repository.updateStock(productId, 0);
        dynamoDb.putItem(request -> request
                .tableName("Products")
                .item(Map.of(
                        "productId", string(missingProductId),
                        "name", string("Second test product"),
                        "stock", AttributeValue.builder().n("3").build()))
                .conditionExpression("attribute_not_exists(productId)"));

        var products = repository.findAll();

        assertTrue(products.contains(new Product(productId, "Test product", 0)));
        assertTrue(products.contains(new Product(missingProductId, "Second test product", 3)));
    }

    @Test
    void returnsEmptyForMissingProduct() {
        assertTrue(repository.findById(missingProductId).isEmpty());
    }

    @Test
    void updatesStock() {
        repository.updateStock(productId, 2);

        assertEquals(new Product(productId, "Test product", 2),
                repository.findById(productId).orElseThrow());
    }

    @Test
    void rejectsStockUpdateForMissingProduct() {
        assertThrows(ConditionalCheckFailedException.class,
                () -> repository.updateStock(missingProductId, 2));

        assertTrue(repository.findById(missingProductId).isEmpty());
    }

    @Test
    void conditionallyDecrementsCurrentStock() {
        repository.decrementStockIfAvailable(productId);
        repository.decrementStockIfAvailable(productId);
        assertEquals(3, repository.findById(productId).orElseThrow().stock());
    }

    @Test
    void conditionalDecrementRejectsZeroStock() {
        repository.updateStock(productId, 0);
        assertThrows(OutOfStockException.class,
                () -> repository.decrementStockIfAvailable(productId));
        assertEquals(0, repository.findById(productId).orElseThrow().stock());
    }

    @Test
    void conditionalDecrementDoesNotCreateMissingProduct() {
        assertThrows(ProductNotFoundException.class,
                () -> repository.decrementStockIfAvailable(missingProductId));
        assertTrue(repository.findById(missingProductId).isEmpty());
    }

    private AttributeValue string(String value) {
        return AttributeValue.builder().s(value).build();
    }
}
