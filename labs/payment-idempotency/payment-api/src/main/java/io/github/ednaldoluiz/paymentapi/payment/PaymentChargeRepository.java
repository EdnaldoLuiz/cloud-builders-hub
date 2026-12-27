package io.github.ednaldoluiz.paymentapi.payment;

import java.time.Instant;
import java.util.Map;
import java.util.Optional;
import org.springframework.beans.factory.annotation.Value;
import org.springframework.stereotype.Repository;
import software.amazon.awssdk.services.dynamodb.DynamoDbClient;
import software.amazon.awssdk.services.dynamodb.model.AttributeValue;

@Repository
public class PaymentChargeRepository {

    private final DynamoDbClient dynamoDb;
    private final String tableName;

    public PaymentChargeRepository(DynamoDbClient dynamoDb,
                                   @Value("${lab.dynamodb.table-name}") String tableName) {
        this.dynamoDb = dynamoDb;
        this.tableName = tableName;
    }

    public void insert(PaymentCharge charge) {
        dynamoDb.putItem(request -> request
                .tableName(tableName)
                .item(toItem(charge))
                .conditionExpression("attribute_not_exists(#id)")
                .expressionAttributeNames(Map.of("#id", "chargeId")));
    }

    public Optional<PaymentCharge> findById(String chargeId) {
        var item = dynamoDb.getItem(request -> request
                .tableName(tableName)
                .key(Map.of("chargeId", string(chargeId)))
                .consistentRead(true)).item();
        if (item.isEmpty()) {
            return Optional.empty();
        }
        return Optional.of(new PaymentCharge(
                item.get("chargeId").s(),
                item.get("intentKey").s(),
                Long.parseLong(item.get("amountMinor").n()),
                item.get("currency").s(),
                Instant.parse(item.get("createdAt").s())));
    }

    static Map<String, AttributeValue> toItem(PaymentCharge charge) {
        return Map.of(
                "chargeId", string(charge.chargeId()),
                "intentKey", string(charge.intentKey()),
                "amountMinor", AttributeValue.fromN(Long.toString(charge.amountMinor())),
                "currency", string(charge.currency()),
                "createdAt", string(charge.createdAt().toString()));
    }

    private static AttributeValue string(String value) {
        return AttributeValue.fromS(value);
    }
}
