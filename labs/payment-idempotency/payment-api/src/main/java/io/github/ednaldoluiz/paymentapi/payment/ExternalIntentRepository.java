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
import software.amazon.awssdk.services.dynamodb.model.Update;

@Repository
class ExternalIntentRepository {
    private final DynamoDbClient dynamoDb;
    private final String intents;
    private final String charges;

    ExternalIntentRepository(DynamoDbClient dynamoDb,
                             @Value("${lab.dynamodb.external-intent-table-name}") String intents,
                             @Value("${lab.dynamodb.table-name}") String charges) {
        this.dynamoDb = dynamoDb;
        this.intents = intents;
        this.charges = charges;
    }

    Optional<ExternalIntent> find(String key) {
        var item = dynamoDb.getItem(r -> r.tableName(intents).key(Map.of("intentKey", s(key)))
                .consistentRead(true)).item();
        if (item.isEmpty()) return Optional.empty();
        return Optional.of(new ExternalIntent(key, item.get("fingerprint").s(),
                item.get("providerKey").s(), item.get("mode").s(), item.get("state").s(),
                item.containsKey("chargeId") ? item.get("chargeId").s() : null));
    }

    void claim(ExternalIntent intent) {
        dynamoDb.putItem(r -> r.tableName(intents).item(Map.of(
                        "intentKey", s(intent.intentKey()), "fingerprint", s(intent.fingerprint()),
                        "providerKey", s(intent.providerKey()), "mode", s(intent.mode()),
                        "state", s("PENDING")))
                .conditionExpression("attribute_not_exists(#key)")
                .expressionAttributeNames(Map.of("#key", "intentKey")));
    }

    void complete(ExternalIntent intent, PaymentCharge receipt) {
        var update = Update.builder().tableName(intents)
                .key(Map.of("intentKey", s(intent.intentKey())))
                .conditionExpression("#state = :pending AND providerKey = :provider")
                .updateExpression("SET #state = :succeeded, chargeId = :charge")
                .expressionAttributeNames(Map.of("#state", "state"))
                .expressionAttributeValues(Map.of(":pending", s("PENDING"), ":succeeded", s("SUCCEEDED"),
                        ":provider", s(intent.providerKey()), ":charge", s(receipt.chargeId()))).build();
        var put = Put.builder().tableName(charges)
                .item(PaymentChargeRepository.toItem(receipt))
                .conditionExpression("attribute_not_exists(#id)")
                .expressionAttributeNames(Map.of("#id", "chargeId")).build();
        dynamoDb.transactWriteItems(r -> r.transactItems(List.of(
                TransactWriteItem.builder().update(update).build(),
                TransactWriteItem.builder().put(put).build())));
    }

    private static AttributeValue s(String value) {
        return AttributeValue.fromS(value);
    }
}
