package io.github.ednaldoluiz.paymentprovider;

import java.time.Instant;
import java.util.Map;
import java.util.Optional;
import org.springframework.beans.factory.annotation.Value;
import org.springframework.stereotype.Repository;
import software.amazon.awssdk.services.dynamodb.DynamoDbClient;
import software.amazon.awssdk.services.dynamodb.model.AttributeValue;

@Repository
class ProviderChargeRepository {
    private final DynamoDbClient dynamoDb;
    private final String table;

    ProviderChargeRepository(DynamoDbClient dynamoDb,
                             @Value("${lab.dynamodb.provider-table-name}") String table) {
        this.dynamoDb = dynamoDb;
        this.table = table;
    }

    void insert(ProviderCharge charge) {
        dynamoDb.putItem(r -> r.tableName(table).item(Map.of(
                        "chargeId", s(charge.chargeId()),
                        "operationId", s(charge.operationId()),
                        "amountMinor", AttributeValue.fromN(Long.toString(charge.amountMinor())),
                        "currency", s(charge.currency()),
                        "createdAt", s(charge.createdAt().toString())))
                .conditionExpression("attribute_not_exists(#id)")
                .expressionAttributeNames(Map.of("#id", "chargeId")));
    }

    Optional<ProviderCharge> find(String id) {
        var item = dynamoDb.getItem(r -> r.tableName(table)
                .key(Map.of("chargeId", s(id))).consistentRead(true)).item();
        if (item.isEmpty()) return Optional.empty();
        return Optional.of(new ProviderCharge(id, item.get("operationId").s(),
                Long.parseLong(item.get("amountMinor").n()), item.get("currency").s(),
                Instant.parse(item.get("createdAt").s())));
    }

    private static AttributeValue s(String value) {
        return AttributeValue.fromS(value);
    }
}
