package io.github.ednaldoluiz.blackfriday.repository;

import io.github.ednaldoluiz.blackfriday.exception.OutOfStockException;
import io.github.ednaldoluiz.blackfriday.exception.ProductNotFoundException;
import io.github.ednaldoluiz.blackfriday.exception.TemporaryPurchaseException;
import io.github.ednaldoluiz.blackfriday.model.Order;
import java.time.Instant;
import java.util.List;
import java.util.Map;
import org.junit.jupiter.api.BeforeEach;
import org.junit.jupiter.api.Test;
import org.mockito.ArgumentCaptor;
import software.amazon.awssdk.services.dynamodb.DynamoDbClient;
import software.amazon.awssdk.services.dynamodb.model.AttributeValue;
import software.amazon.awssdk.services.dynamodb.model.CancellationReason;
import software.amazon.awssdk.services.dynamodb.model.TransactWriteItemsRequest;
import software.amazon.awssdk.services.dynamodb.model.TransactWriteItemsResponse;
import software.amazon.awssdk.services.dynamodb.model.TransactionCanceledException;
import software.amazon.awssdk.services.dynamodb.model.TransactionInProgressException;

import static org.junit.jupiter.api.Assertions.assertEquals;
import static org.junit.jupiter.api.Assertions.assertFalse;
import static org.junit.jupiter.api.Assertions.assertThrows;
import static org.junit.jupiter.api.Assertions.assertTrue;
import static org.mockito.ArgumentMatchers.any;
import static org.mockito.Mockito.mock;
import static org.mockito.Mockito.times;
import static org.mockito.Mockito.verify;
import static org.mockito.Mockito.when;

class PurchaseTransactionRepositoryTests {

    private DynamoDbClient client;
    private PurchaseTransactionRepository repository;
    private final Order order = new Order("order-1", "product-1", Instant.EPOCH);

    @BeforeEach
    void setUp() {
        client = mock(DynamoDbClient.class);
        repository = new PurchaseTransactionRepository(client);
    }

    @Test
    void retriesConflictWithSameRequestAndToken() {
        when(client.transactWriteItems(any(TransactWriteItemsRequest.class)))
                .thenThrow(canceled(reason("TransactionConflict"), reason("None")))
                .thenReturn(TransactWriteItemsResponse.builder().build());

        repository.save(order);

        var captor = ArgumentCaptor.forClass(TransactWriteItemsRequest.class);
        verify(client, times(2)).transactWriteItems(captor.capture());
        var request = captor.getAllValues().get(0);
        assertEquals(request, captor.getAllValues().get(1));
        assertFalse(request.clientRequestToken().isBlank());
        assertTrue(request.clientRequestToken().length() <= 36);
        assertEquals(2, request.transactItems().size());
        assertEquals("Products", request.transactItems().get(0).update().tableName());
        assertEquals("SET #stock = #stock - :one", request.transactItems().get(0).update().updateExpression());
        assertEquals("attribute_exists(productId) AND #stock > :zero",
                request.transactItems().get(0).update().conditionExpression());
        assertEquals("Orders", request.transactItems().get(1).put().tableName());
        assertEquals("attribute_not_exists(orderId)", request.transactItems().get(1).put().conditionExpression());
        assertEquals("order-1", request.transactItems().get(1).put().item().get("orderId").s());
    }

    @Test
    void stopsAfterThreeTransientCancellations() {
        when(client.transactWriteItems(any(TransactWriteItemsRequest.class)))
                .thenThrow(canceled(reason("TransactionConflict"), reason("None")));

        assertThrows(TemporaryPurchaseException.class, () -> repository.save(order));
        verify(client, times(3)).transactWriteItems(any(TransactWriteItemsRequest.class));
    }

    @Test
    void rejectsMissingProductWithoutRetry() {
        when(client.transactWriteItems(any(TransactWriteItemsRequest.class)))
                .thenThrow(canceled(reason("ConditionalCheckFailed"), reason("None")));

        assertThrows(ProductNotFoundException.class, () -> repository.save(order));
        verify(client).transactWriteItems(any(TransactWriteItemsRequest.class));
    }

    @Test
    void rejectsExhaustedStockWithoutRetry() {
        var stockFailure = CancellationReason.builder().code("ConditionalCheckFailed")
                .item(Map.of("stock", AttributeValue.builder().n("0").build())).build();
        when(client.transactWriteItems(any(TransactWriteItemsRequest.class)))
                .thenThrow(canceled(stockFailure, reason("None")));

        assertThrows(OutOfStockException.class, () -> repository.save(order));
        verify(client).transactWriteItems(any(TransactWriteItemsRequest.class));
    }

    @Test
    void doesNotRetryOrMisclassifyMixedPermanentFailure() {
        when(client.transactWriteItems(any(TransactWriteItemsRequest.class)))
                .thenThrow(canceled(reason("TransactionConflict"), reason("ConditionalCheckFailed")));

        assertThrows(TransactionCanceledException.class, () -> repository.save(order));
        verify(client).transactWriteItems(any(TransactWriteItemsRequest.class));
    }

    @Test
    void keepsUnknownCancellationTechnical() {
        when(client.transactWriteItems(any(TransactWriteItemsRequest.class)))
                .thenThrow(TransactionCanceledException.builder().message("unknown").build());

        assertThrows(TransactionCanceledException.class, () -> repository.save(order));
        verify(client).transactWriteItems(any(TransactWriteItemsRequest.class));
    }

    @Test
    void treatsInProgressAsUnresolvedWithoutNewLogicalPurchase() {
        when(client.transactWriteItems(any(TransactWriteItemsRequest.class)))
                .thenThrow(TransactionInProgressException.builder().message("pending").build());

        assertThrows(TemporaryPurchaseException.class, () -> repository.save(order));
        verify(client).transactWriteItems(any(TransactWriteItemsRequest.class));
    }

    private static CancellationReason reason(String code) {
        return CancellationReason.builder().code(code).build();
    }

    private static TransactionCanceledException canceled(CancellationReason... reasons) {
        return TransactionCanceledException.builder().cancellationReasons(List.of(reasons)).build();
    }
}
