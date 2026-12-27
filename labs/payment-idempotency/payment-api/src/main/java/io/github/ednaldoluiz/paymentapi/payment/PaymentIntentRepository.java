package io.github.ednaldoluiz.paymentapi.payment;

import java.util.List;
import java.util.Map;
import java.util.Optional;
import org.springframework.beans.factory.annotation.Value;
import org.springframework.stereotype.Repository;
import software.amazon.awssdk.services.dynamodb.DynamoDbClient;
import software.amazon.awssdk.services.dynamodb.model.AttributeValue;
import software.amazon.awssdk.services.dynamodb.model.Put;
import software.amazon.awssdk.services.dynamodb.model.TransactWriteItem;

@Repository
public class PaymentIntentRepository {

    private final DynamoDbClient dynamoDb;
    private final String intentTable;
    private final String chargeTable;

    public PaymentIntentRepository(DynamoDbClient dynamoDb,
                                   @Value("${lab.dynamodb.intent-table-name}") String intentTable,
                                   @Value("${lab.dynamodb.table-name}") String chargeTable) {
        this.dynamoDb = dynamoDb;
        this.intentTable = intentTable;
        this.chargeTable = chargeTable;
    }

    Optional<PaymentIntentRecord> find(String key) {
        var item = dynamoDb.getItem(r -> r.tableName(intentTable)
                .key(Map.of("intentKey", AttributeValue.fromS(key)))
                .consistentRead(true)).item();
        if (item.isEmpty()) {
            return Optional.empty();
        }
        return Optional.of(new PaymentIntentRecord(
                key, item.get("fingerprint").s(), item.get("chargeId").s()));
    }

    /** Intentionally unsafe S02 write. Two callers can overwrite the intent record. */
    void saveUnchecked(PaymentIntentRecord intent) {
        dynamoDb.putItem(r -> r.tableName(intentTable).item(toItem(intent)));
    }

    void insertAtomically(PaymentIntentRecord intent, PaymentCharge charge) {
        var claim = Put.builder().tableName(intentTable)
                .item(toItem(intent))
                .conditionExpression("attribute_not_exists(#key)")
                .expressionAttributeNames(Map.of("#key", "intentKey")).build();
        var effect = Put.builder().tableName(chargeTable)
                .item(PaymentChargeRepository.toItem(charge))
                .conditionExpression("attribute_not_exists(#id)")
                .expressionAttributeNames(Map.of("#id", "chargeId")).build();

        dynamoDb.transactWriteItems(r -> r.clientRequestToken(charge.chargeId())
                .transactItems(List.of(
                        TransactWriteItem.builder().put(claim).build(),
                        TransactWriteItem.builder().put(effect).build())));
    }

    private static Map<String, AttributeValue> toItem(PaymentIntentRecord intent) {
        return Map.of(
                "intentKey", AttributeValue.fromS(intent.intentKey()),
                "fingerprint", AttributeValue.fromS(intent.fingerprint()),
                "chargeId", AttributeValue.fromS(intent.chargeId()));
    }
}
