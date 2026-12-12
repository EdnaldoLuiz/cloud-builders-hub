package io.github.ednaldoluiz.blackfriday.repository;

import io.github.ednaldoluiz.blackfriday.exception.OutOfStockException;
import io.github.ednaldoluiz.blackfriday.exception.ProductNotFoundException;
import io.github.ednaldoluiz.blackfriday.exception.TemporaryPurchaseException;
import io.github.ednaldoluiz.blackfriday.model.Order;
import java.util.List;
import java.util.Map;
import java.util.UUID;
import java.util.concurrent.ThreadLocalRandom;
import io.github.ednaldoluiz.blackfriday.config.LabResources;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.stereotype.Repository;
import software.amazon.awssdk.services.dynamodb.DynamoDbClient;
import software.amazon.awssdk.services.dynamodb.model.AttributeValue;
import software.amazon.awssdk.services.dynamodb.model.CancellationReason;
import software.amazon.awssdk.services.dynamodb.model.Put;
import software.amazon.awssdk.services.dynamodb.model.ReturnValuesOnConditionCheckFailure;
import software.amazon.awssdk.services.dynamodb.model.TransactWriteItem;
import software.amazon.awssdk.services.dynamodb.model.TransactWriteItemsRequest;
import software.amazon.awssdk.services.dynamodb.model.TransactionCanceledException;
import software.amazon.awssdk.services.dynamodb.model.TransactionInProgressException;
import software.amazon.awssdk.services.dynamodb.model.Update;

/** Persists the stock decrement and the order as one atomic transaction. */
@Repository
public class PurchaseTransactionRepository {

    private static final int MAX_ATTEMPTS = 3;
    private final DynamoDbClient dynamoDb;

    private final LabResources resources;

    /** Convenience constructor for direct local test fixtures. */
    public PurchaseTransactionRepository(DynamoDbClient dynamoDb) {
        this(dynamoDb, LabResources.local());
    }

    @Autowired
    public PurchaseTransactionRepository(DynamoDbClient dynamoDb, LabResources resources) {
        this.dynamoDb = dynamoDb;
        this.resources = resources;
    }

    public void save(Order order) {
        var decrement = Update.builder()
                .tableName(resources.productsTable())
                .key(Map.of("productId", string(order.productId())))
                .updateExpression("SET #stock = #stock - :one")
                .conditionExpression("attribute_exists(productId) AND #stock > :zero")
                .expressionAttributeNames(Map.of("#stock", "stock"))
                .expressionAttributeValues(Map.of(
                        ":one", AttributeValue.builder().n("1").build(),
                        ":zero", AttributeValue.builder().n("0").build()))
                .returnValuesOnConditionCheckFailure(ReturnValuesOnConditionCheckFailure.ALL_OLD)
                .build();

        var createOrder = Put.builder()
                .tableName(resources.ordersTable())
                .item(Map.of("orderId", string(order.orderId()),
                        "productId", string(order.productId()),
                        "createdAt", string(order.createdAt().toString())))
                .conditionExpression("attribute_not_exists(orderId)")
                .build();

        // One immutable request and token per logical attempt, reused for retries.
        // A new HTTP purchase is a different logical attempt.
        var request = TransactWriteItemsRequest.builder()
                .clientRequestToken(UUID.randomUUID().toString())
                .transactItems(TransactWriteItem.builder().update(decrement).build(),
                        TransactWriteItem.builder().put(createOrder).build())
                .build();

        for (int attempt = 1; attempt <= MAX_ATTEMPTS; attempt++) {
            try {
                dynamoDb.transactWriteItems(request);
                return;
            } catch (TransactionCanceledException exception) {
                var reasons = exception.cancellationReasons();
                // Reason indices correspond to the update and put above.
                if (reasons.size() == 2
                        && "ConditionalCheckFailed".equals(reasons.get(0).code())
                        && noFailure(reasons.get(1))) {
                    var item = reasons.get(0).item();
                    if (item.isEmpty()) {
                        throw new ProductNotFoundException(order.productId());
                    }
                    var stock = item.get("stock");
                    if (stock != null && stock.n() != null && Integer.parseInt(stock.n()) <= 0) {
                        throw new OutOfStockException(order.productId());
                    }
                }

                // Retry only explicitly transient cancellations. Unknown or
                // permanent/mixed failures must not become stock rejections.
                if (!retryableCancellation(reasons)) {
                    throw exception;
                }
                if (attempt == MAX_ATTEMPTS) {
                    throw new TemporaryPurchaseException("Transaction retry limit reached", exception);
                }
                backoff(attempt);
            } catch (TransactionInProgressException exception) {
                // The SDK may already have retried an in-progress request.
                // Do not initiate another logical purchase on an ambiguous result.
                throw new TemporaryPurchaseException("Transaction still in progress", exception);
            }
        }
    }

    private static boolean noFailure(CancellationReason reason) {
        return reason.code() == null || "None".equals(reason.code());
    }

    private static boolean transientFailure(CancellationReason reason) {
        return "TransactionConflict".equals(reason.code())
                || "ProvisionedThroughputExceeded".equals(reason.code())
                || "ThrottlingError".equals(reason.code());
    }

    private static boolean retryableCancellation(List<CancellationReason> reasons) {
        return reasons.size() == 2
                && reasons.stream().anyMatch(PurchaseTransactionRepository::transientFailure)
                && reasons.stream().allMatch(reason -> noFailure(reason) || transientFailure(reason));
    }

    private static void backoff(int attempt) {
        try {
            long base = 20L * attempt;
            Thread.sleep(base + ThreadLocalRandom.current().nextLong(base));
        } catch (InterruptedException exception) {
            Thread.currentThread().interrupt();
            throw new TemporaryPurchaseException("Transaction retry interrupted", exception);
        }
    }

    private static AttributeValue string(String value) {
        return AttributeValue.builder().s(value).build();
    }
}
