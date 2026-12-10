package io.github.ednaldoluiz.blackfriday.service;

import io.github.ednaldoluiz.blackfriday.exception.OutOfStockException;
import io.github.ednaldoluiz.blackfriday.exception.ProductNotFoundException;
import io.github.ednaldoluiz.blackfriday.model.Order;
import io.github.ednaldoluiz.blackfriday.repository.OrderRepository;
import io.github.ednaldoluiz.blackfriday.repository.ProductRepository;
import io.github.ednaldoluiz.blackfriday.repository.PurchaseTransactionRepository;
import io.github.ednaldoluiz.blackfriday.service.strategy.TransactionalPurchaseStrategy;
import java.time.Instant;
import java.util.ArrayList;
import java.util.List;
import java.util.Map;
import java.util.UUID;
import java.util.concurrent.Callable;
import java.util.concurrent.CountDownLatch;
import java.util.concurrent.Executors;
import java.util.concurrent.Future;
import java.util.concurrent.TimeUnit;
import org.junit.jupiter.api.AfterEach;
import org.junit.jupiter.api.BeforeEach;
import org.junit.jupiter.api.Test;
import org.junit.jupiter.api.condition.EnabledIfEnvironmentVariable;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.boot.test.context.SpringBootTest;
import org.springframework.test.context.ActiveProfiles;
import software.amazon.awssdk.services.dynamodb.DynamoDbClient;
import software.amazon.awssdk.services.dynamodb.model.AttributeValue;
import software.amazon.awssdk.services.dynamodb.model.TransactionCanceledException;

import static org.junit.jupiter.api.Assertions.assertEquals;
import static org.junit.jupiter.api.Assertions.assertFalse;
import static org.junit.jupiter.api.Assertions.assertNotNull;
import static org.junit.jupiter.api.Assertions.assertThrows;
import static org.junit.jupiter.api.Assertions.assertTrue;
import static org.mockito.Mockito.mock;
import static org.mockito.Mockito.when;

@SpringBootTest(
        webEnvironment = SpringBootTest.WebEnvironment.NONE,
        properties = "lab.purchase-strategy=transactional")
@ActiveProfiles("local")
@EnabledIfEnvironmentVariable(named = "RUN_DYNAMODB_LOCAL_TESTS", matches = "true")
class TransactionalPurchaseStrategyTests {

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
        productId = "test-transactional-" + UUID.randomUUID();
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

    @Test
    void confirmsOnlyOneConcurrentPurchaseOfLastUnit() throws Exception {
        assertConcurrentPurchases(1, 2);
    }

    @Test
    void confirmsOnlyAvailableUnitsUnderContention() throws Exception {
        assertConcurrentPurchases(3, 12);
    }

    private void assertConcurrentPurchases(int initialStock, int attempts) throws Exception {
        seedProduct(initialStock);

        // Independent strategy objects share only the database, not a Java lock.
        var other = new TransactionalPurchaseStrategy(new PurchaseTransactionRepository(dynamoDb), new OrderFactory());
        var ready = new CountDownLatch(attempts);
        var start = new CountDownLatch(1);
        var executor = Executors.newFixedThreadPool(attempts);
        var futures = new ArrayList<Future<Boolean>>();
        java.util.function.Function<Boolean, Callable<Boolean>> task = useOther -> () -> {
            ready.countDown();
            if (!start.await(10, TimeUnit.SECONDS)) {
                throw new IllegalStateException("Purchase start timed out");
            }
            try {
                if (useOther) {
                    other.purchase(productId);
                } else {
                    purchaseService.purchase(productId);
                }
                return true;
            } catch (OutOfStockException expected) {
                return false;
            }
        };

        int confirmed = 0;
        try {
            for (int i = 0; i < attempts; i++) {
                futures.add(executor.submit(task.apply(i % 2 == 1)));
            }
            assertTrue(ready.await(10, TimeUnit.SECONDS), "All callers must be ready");
            start.countDown();

            long deadline = System.nanoTime() + TimeUnit.SECONDS.toNanos(30);
            for (Future<Boolean> future : futures) {
                long remaining = Math.max(0, deadline - System.nanoTime());
                if (future.get(remaining, TimeUnit.NANOSECONDS)) {
                    confirmed++;
                }
            }
        } finally {
            start.countDown();
            executor.shutdownNow();
            assertTrue(executor.awaitTermination(30, TimeUnit.SECONDS),
                    "Purchase workers must terminate before fixture cleanup");
        }

        assertEquals(initialStock, confirmed);
        assertEquals(attempts - initialStock, attempts - confirmed);
        assertEquals(0, currentStock());
        assertEquals(initialStock, ordersForProduct().size());
        assertEquals(initialStock, ordersForProduct().stream()
                .map(Order::orderId).distinct().count());
        assertEquals(initialStock, currentStock() + ordersForProduct().size());
    }

    @Test
    void preservesStockWhenRealOrderWriteIsRejected() {
        seedProduct(1);

        var original = new Order(UUID.randomUUID().toString(), productId, Instant.now());
        orderRepository.save(original);
        var factory = mock(OrderFactory.class);
        // Same ID, different timestamp: the real transaction must reject the conditional Put.
        when(factory.create(productId)).thenReturn(
                new Order(original.orderId(), productId, original.createdAt().plusSeconds(1)));
        var strategy = new TransactionalPurchaseStrategy(new PurchaseTransactionRepository(dynamoDb), factory);

        var failure = assertThrows(TransactionCanceledException.class, () -> strategy.purchase(productId));
        assertEquals("ConditionalCheckFailed", failure.cancellationReasons().get(1).code());

        assertEquals(1, currentStock());
        assertEquals(List.of(original), ordersForProduct());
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
