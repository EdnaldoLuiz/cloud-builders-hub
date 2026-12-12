package io.github.ednaldoluiz.blackfriday.repository;

import io.github.ednaldoluiz.blackfriday.config.LabResources;
import io.github.ednaldoluiz.blackfriday.model.Order;
import java.time.Instant;
import java.util.function.Consumer;
import org.junit.jupiter.api.Test;
import org.mockito.ArgumentCaptor;
import software.amazon.awssdk.services.dynamodb.DynamoDbClient;
import software.amazon.awssdk.services.dynamodb.model.*;
import software.amazon.awssdk.services.dynamodb.paginators.ScanIterable;
import static org.junit.jupiter.api.Assertions.*;
import static org.mockito.ArgumentMatchers.any;
import static org.mockito.Mockito.*;

class ManagedTableRoutingTests {
    private final LabResources resources = new LabResources(
            "drop-lab-products", "drop-lab-orders", "drop-lab-assets-example");
    private final Order order = new Order("order-1", "product-1", Instant.EPOCH);

    @Test
    @SuppressWarnings("unchecked")
    void productReadsAndBothWritesUseDedicatedTable() {
        var client = mock(DynamoDbClient.class);
        when(client.getItem(org.mockito.ArgumentMatchers.<Consumer<GetItemRequest.Builder>>any())).thenReturn(GetItemResponse.builder().build());
        var repo = new ProductRepository(client, resources);
        repo.findById("product-1");
        repo.updateStock("product-1", 0);
        repo.decrementStockIfAvailable("product-1");

        ArgumentCaptor<Consumer<GetItemRequest.Builder>> get = ArgumentCaptor.forClass(Consumer.class);
        verify(client).getItem(get.capture());
        var getBuilder = GetItemRequest.builder();
        get.getValue().accept(getBuilder);
        assertEquals(resources.productsTable(), getBuilder.build().tableName());

        ArgumentCaptor<Consumer<UpdateItemRequest.Builder>> updates = ArgumentCaptor.forClass(Consumer.class);
        verify(client, times(2)).updateItem(updates.capture());
        for (var update : updates.getAllValues()) {
            var builder = UpdateItemRequest.builder();
            update.accept(builder);
            assertEquals(resources.productsTable(), builder.build().tableName());
        }
    }

    @Test
    @SuppressWarnings("unchecked")
    void orderWriteUsesDedicatedTable() {
        var client = mock(DynamoDbClient.class);
        new OrderRepository(client, resources).save(order);
        ArgumentCaptor<Consumer<PutItemRequest.Builder>> put = ArgumentCaptor.forClass(Consumer.class);
        verify(client).putItem(put.capture());
        var builder = PutItemRequest.builder();
        put.getValue().accept(builder);
        assertEquals(resources.ordersTable(), builder.build().tableName());
    }

    @Test
    @SuppressWarnings("unchecked")
    void paginatedReadsUseBothDedicatedTables() {
        var client = mock(DynamoDbClient.class);
        when(client.scanPaginator(org.mockito.ArgumentMatchers.<Consumer<ScanRequest.Builder>>any()))
                .thenAnswer(invocation -> {
                    Consumer<ScanRequest.Builder> consumer = invocation.getArgument(0);
                    var builder = ScanRequest.builder();
                    consumer.accept(builder);
                    return new ScanIterable(client, builder.build());
                });
        when(client.scan(any(ScanRequest.class))).thenReturn(ScanResponse.builder().build());

        assertTrue(new ProductRepository(client, resources).findAll().isEmpty());
        assertTrue(new OrderRepository(client, resources).findAll().isEmpty());

        var requests = ArgumentCaptor.forClass(ScanRequest.class);
        verify(client, times(2)).scan(requests.capture());
        assertEquals(resources.productsTable(), requests.getAllValues().get(0).tableName());
        assertEquals(resources.ordersTable(), requests.getAllValues().get(1).tableName());
        assertTrue(requests.getAllValues().stream().allMatch(request -> Boolean.TRUE.equals(request.consistentRead())));
    }

    @Test
    void transactionUsesBothDedicatedTables() {
        var client = mock(DynamoDbClient.class);
        new PurchaseTransactionRepository(client, resources).save(order);
        var request = ArgumentCaptor.forClass(TransactWriteItemsRequest.class);
        verify(client).transactWriteItems(request.capture());
        assertEquals(resources.productsTable(), request.getValue().transactItems().get(0).update().tableName());
        assertEquals(resources.ordersTable(), request.getValue().transactItems().get(1).put().tableName());
    }
}
