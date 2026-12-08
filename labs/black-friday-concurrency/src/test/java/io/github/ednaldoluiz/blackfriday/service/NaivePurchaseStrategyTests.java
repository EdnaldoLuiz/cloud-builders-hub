package io.github.ednaldoluiz.blackfriday.service;

import io.github.ednaldoluiz.blackfriday.exception.OutOfStockException;
import io.github.ednaldoluiz.blackfriday.exception.ProductNotFoundException;
import io.github.ednaldoluiz.blackfriday.model.Order;
import io.github.ednaldoluiz.blackfriday.repository.OrderRepository;
import io.github.ednaldoluiz.blackfriday.repository.ProductRepository;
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

import static org.junit.jupiter.api.Assertions.assertEquals;
import static org.junit.jupiter.api.Assertions.assertFalse;
import static org.junit.jupiter.api.Assertions.assertNotNull;
import static org.junit.jupiter.api.Assertions.assertThrows;
import static org.junit.jupiter.api.Assertions.assertTrue;

@SpringBootTest(
        webEnvironment = SpringBootTest.WebEnvironment.NONE,
        properties = "lab.purchase-strategy=naive")
@ActiveProfiles("local")
@EnabledIfEnvironmentVariable(named = "RUN_DYNAMODB_LOCAL_TESTS", matches = "true")
class NaivePurchaseStrategyTests {

    @Autowired
    private PurchaseService purchaseService;

    @Autowired
    private ProductRepository productRepository;

    @Autowired
    private OrderRepository orderRepository;

    @Autowired
    private DynamoDbClient dynamoDb;

    private String productId;

    @BeforeEach
    void setUp() {
        productId = "test-purchase-" + UUID.randomUUID();
    }

    @AfterEach
    void tearDown() {
        for (Order order : ordersForProduct()) {
            dynamoDb.deleteItem(request -> request
                    .tableName("Orders")
                    .key(Map.of("orderId", string(order.orderId()))));
        }

        dynamoDb.deleteItem(request -> request
                .tableName("Products")
                .key(Map.of("productId", string(productId))));
    }

    @Test
    void purchasesAvailableProduct() {
        seedProduct(1);

        Order order = purchaseService.purchase(productId);

        assertEquals(productId, order.productId());
        assertFalse(order.orderId().isBlank());
        assertNotNull(order.createdAt());
        assertEquals(0, currentStock());
        assertEquals(List.of(order), ordersForProduct());
    }

    @Test
    void rejectsPurchaseWhenOutOfStock() {
        seedProduct(0);

        assertThrows(OutOfStockException.class,
                () -> purchaseService.purchase(productId));

        assertEquals(0, currentStock());
        assertTrue(ordersForProduct().isEmpty());
    }

    @Test
    void rejectsPurchaseForMissingProduct() {
        assertThrows(ProductNotFoundException.class,
                () -> purchaseService.purchase(productId));

        assertTrue(productRepository.findById(productId).isEmpty());
        assertTrue(ordersForProduct().isEmpty());
    }

    @Test
    void confirmsOnlyOneSequentialPurchaseOfLastUnit() {
        seedProduct(1);

        Order first = purchaseService.purchase(productId);
        assertThrows(OutOfStockException.class,
                () -> purchaseService.purchase(productId));

        assertEquals(0, currentStock());
        assertEquals(List.of(first), ordersForProduct());
    }

    private void seedProduct(int stock) {
        dynamoDb.putItem(request -> request
                .tableName("Products")
                .item(Map.of(
                        "productId", string(productId),
                        "name", string("Test product"),
                        "stock", AttributeValue.builder().n(Integer.toString(stock)).build()))
                .conditionExpression("attribute_not_exists(productId)"));
    }

    private int currentStock() {
        return productRepository.findById(productId).orElseThrow().stock();
    }

    private List<Order> ordersForProduct() {
        return orderRepository.findAll().stream()
                .filter(order -> productId.equals(order.productId()))
                .toList();
    }

    private AttributeValue string(String value) {
        return AttributeValue.builder().s(value).build();
    }
}
