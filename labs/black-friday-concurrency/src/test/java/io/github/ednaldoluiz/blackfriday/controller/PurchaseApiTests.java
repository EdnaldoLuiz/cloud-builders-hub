package io.github.ednaldoluiz.blackfriday.controller;

import io.github.ednaldoluiz.blackfriday.model.Order;
import io.github.ednaldoluiz.blackfriday.repository.OrderRepository;
import io.github.ednaldoluiz.blackfriday.repository.ProductRepository;
import java.time.Instant;
import java.util.Map;
import java.util.UUID;
import org.junit.jupiter.api.AfterEach;
import org.junit.jupiter.api.BeforeEach;
import org.junit.jupiter.api.Test;
import org.junit.jupiter.api.condition.EnabledIfEnvironmentVariable;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.boot.test.context.SpringBootTest;
import org.springframework.http.MediaType;
import org.springframework.test.context.ActiveProfiles;
import org.springframework.test.web.servlet.MockMvc;
import org.springframework.test.web.servlet.setup.MockMvcBuilders;
import org.springframework.web.context.WebApplicationContext;
import software.amazon.awssdk.services.dynamodb.DynamoDbClient;
import software.amazon.awssdk.services.dynamodb.model.AttributeValue;

import static org.hamcrest.Matchers.hasItem;
import static org.junit.jupiter.api.Assertions.assertEquals;
import static org.junit.jupiter.api.Assertions.assertTrue;
import static org.springframework.test.web.servlet.request.MockMvcRequestBuilders.get;
import static org.springframework.test.web.servlet.request.MockMvcRequestBuilders.post;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.jsonPath;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.status;

@SpringBootTest(properties = "lab.purchase-strategy=naive")
@ActiveProfiles("local")
@EnabledIfEnvironmentVariable(named = "RUN_DYNAMODB_LOCAL_TESTS", matches = "true")
class PurchaseApiTests {

    @Autowired
    private WebApplicationContext context;

    @Autowired
    private DynamoDbClient dynamoDb;

    @Autowired
    private ProductRepository products;

    @Autowired
    private OrderRepository orders;

    private MockMvc mvc;
    private String productId;

    @BeforeEach
    void setUp() {
        mvc = MockMvcBuilders.webAppContextSetup(context).build();
        productId = "test-api-" + UUID.randomUUID();
    }

    @AfterEach
    void tearDown() {
        for (Order order : orders.findAll()) {
            if (productId.equals(order.productId())) {
                dynamoDb.deleteItem(request -> request.tableName("Orders")
                        .key(Map.of("orderId", string(order.orderId()))));
            }
        }
        dynamoDb.deleteItem(request -> request.tableName("Products")
                .key(Map.of("productId", string(productId))));
    }

    @Test
    void returnsProductAndStock() throws Exception {
        seedProduct(1);

        mvc.perform(get("/api/products/{id}", productId))
                .andExpect(status().isOk())
                .andExpect(jsonPath("$.productId").value(productId))
                .andExpect(jsonPath("$.name").value("API test product"))
                .andExpect(jsonPath("$.stock").value(1));
    }

    @Test
    void listsProductsWithCurrentStock() throws Exception {
        seedProduct(0);

        mvc.perform(get("/api/products"))
                .andExpect(status().isOk())
                .andExpect(jsonPath("$").isArray())
                .andExpect(jsonPath("$[?(@.productId == '" + productId + "')].name",
                        hasItem("API test product")))
                .andExpect(jsonPath("$[?(@.productId == '" + productId + "')].stock",
                        hasItem(0)));
    }

    @Test
    void listsSeedCatalog() throws Exception {
        mvc.perform(get("/api/products"))
                .andExpect(status().isOk())
                .andExpect(jsonPath("$[*].productId", hasItem("headphone-001")))
                .andExpect(jsonPath("$[*].productId", hasItem("smartwatch-001")))
                .andExpect(jsonPath("$[*].productId", hasItem("keyboard-001")))
                .andExpect(jsonPath("$[*].productId", hasItem("mouse-001")));
    }

    @Test
    void returnsNotFoundForMissingProduct() throws Exception {
        mvc.perform(get("/api/products/{id}", productId))
                .andExpect(status().isNotFound())
                .andExpect(jsonPath("$.code").value("PRODUCT_NOT_FOUND"))
                .andExpect(jsonPath("$.message").isString());
    }

    @Test
    void confirmsAndPersistsPurchase() throws Exception {
        seedProduct(1);

        mvc.perform(post("/api/orders").contentType(MediaType.APPLICATION_JSON)
                        .content(purchaseBody()))
                .andExpect(status().isCreated())
                .andExpect(jsonPath("$.productId").value(productId))
                .andExpect(jsonPath("$.orderId").isString())
                .andExpect(jsonPath("$.createdAt").isString());

        assertEquals(0, products.findById(productId).orElseThrow().stock());
        assertEquals(1L, orders.findAll().stream()
                .filter(order -> productId.equals(order.productId())).count());
    }

    @Test
    void rejectsPurchaseWithoutStock() throws Exception {
        seedProduct(0);

        mvc.perform(post("/api/orders").contentType(MediaType.APPLICATION_JSON)
                        .content(purchaseBody()))
                .andExpect(status().isConflict())
                .andExpect(jsonPath("$.code").value("OUT_OF_STOCK"));

        assertEquals(0, products.findById(productId).orElseThrow().stock());
        assertNoOrders();
    }

    @Test
    void rejectsPurchaseForMissingProduct() throws Exception {
        mvc.perform(post("/api/orders").contentType(MediaType.APPLICATION_JSON)
                        .content(purchaseBody()))
                .andExpect(status().isNotFound())
                .andExpect(jsonPath("$.code").value("PRODUCT_NOT_FOUND"));
        assertTrue(products.findById(productId).isEmpty());
        assertNoOrders();
    }

    @Test
    void rejectsBlankProductId() throws Exception {
        mvc.perform(post("/api/orders").contentType(MediaType.APPLICATION_JSON)
                        .content("{\"productId\":\" \"}"))
                .andExpect(status().isBadRequest())
                .andExpect(jsonPath("$.code").value("INVALID_REQUEST"));
    }

    @Test
    void rejectsMissingProductId() throws Exception {
        mvc.perform(post("/api/orders").contentType(MediaType.APPLICATION_JSON)
                        .content("{}"))
                .andExpect(status().isBadRequest())
                .andExpect(jsonPath("$.code").value("INVALID_REQUEST"));
    }

    @Test
    void rejectsMalformedJson() throws Exception {
        mvc.perform(post("/api/orders").contentType(MediaType.APPLICATION_JSON)
                        .content("{"))
                .andExpect(status().isBadRequest())
                .andExpect(jsonPath("$.code").value("INVALID_REQUEST"));
    }

    @Test
    void listsPersistedOrders() throws Exception {
        Order order = new Order("test-api-order-" + UUID.randomUUID(), productId,
                Instant.parse("2026-01-01T12:00:00Z"));
        orders.save(order);

        mvc.perform(get("/api/orders"))
                .andExpect(status().isOk())
                .andExpect(jsonPath("$[*].orderId", hasItem(order.orderId())));
    }

    private void seedProduct(int stock) {
        dynamoDb.putItem(request -> request.tableName("Products")
                .item(Map.of("productId", string(productId),
                        "name", string("API test product"),
                        "stock", AttributeValue.builder().n(Integer.toString(stock)).build()))
                .conditionExpression("attribute_not_exists(productId)"));
    }

    private void assertNoOrders() {
        assertTrue(orders.findAll().stream()
                .noneMatch(order -> productId.equals(order.productId())));
    }

    private String purchaseBody() {
        return "{\"productId\":\"" + productId + "\"}";
    }

    private AttributeValue string(String value) {
        return AttributeValue.builder().s(value).build();
    }
}
