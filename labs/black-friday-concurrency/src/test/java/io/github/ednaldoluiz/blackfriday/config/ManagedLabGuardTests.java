package io.github.ednaldoluiz.blackfriday.config;

import org.junit.jupiter.api.Test;
import org.springframework.mock.env.MockEnvironment;
import software.amazon.awssdk.services.dynamodb.DynamoDbClient;
import software.amazon.awssdk.services.dynamodb.model.*;
import java.util.Map;
import static org.junit.jupiter.api.Assertions.*;
import static org.mockito.ArgumentMatchers.any;
import static org.mockito.Mockito.*;

class ManagedLabGuardTests {
    private static final String ACCOUNT = "123456789012";
    private static final String NAME = "drop-lab-products";
    private static final String ARN = "arn:aws:dynamodb:us-east-1:" + ACCOUNT + ":table/" + NAME;
    private final DynamoDbClient client = mock(DynamoDbClient.class);

    private TableDescription.Builder table() {
        return TableDescription.builder().tableName(NAME).tableArn(ARN).tableStatus(TableStatus.ACTIVE)
                .billingModeSummary(b -> b.billingMode(BillingMode.PAY_PER_REQUEST))
                .keySchema(KeySchemaElement.builder().attributeName("productId").keyType(KeyType.HASH).build())
                .attributeDefinitions(AttributeDefinition.builder().attributeName("productId")
                        .attributeType(ScalarAttributeType.S).build());
    }
    private Tag[] tags() {
        return Map.of("Project", "black-friday-experiment", "Application", "drop",
                "Environment", "lab", "ManagedBy", "terraform", "Temporary", "true")
                .entrySet().stream().map(e -> Tag.builder().key(e.getKey()).value(e.getValue()).build())
                .toArray(Tag[]::new);
    }
    private void tableResponse(TableDescription value) {
        when(client.describeTable(any(DescribeTableRequest.class)))
                .thenReturn(DescribeTableResponse.builder().table(value).build());
    }

    @Test void accountMustBeExplicitAndMatch() {
        assertThrows(IllegalStateException.class, () -> ManagedLabGuard.expectedAccount(new MockEnvironment()));
        assertEquals(ACCOUNT, ManagedLabGuard.expectedAccount(new MockEnvironment()
                .withProperty("lab.aws.expected-account-id", ACCOUNT)));
        assertDoesNotThrow(() -> ManagedLabGuard.verifyAccount(ACCOUNT, ACCOUNT));
        assertThrows(IllegalStateException.class, () -> ManagedLabGuard.verifyAccount(ACCOUNT, "000000000000"));
    }

    @Test void verifiesDedicatedTableAndTags() {
        tableResponse(table().build());
        when(client.listTagsOfResource(any(ListTagsOfResourceRequest.class)))
                .thenReturn(ListTagsOfResourceResponse.builder().tags(tags()).build());
        assertDoesNotThrow(() -> ManagedLabGuard.verifyTable(client, ACCOUNT, NAME, "productId"));
        verify(client).describeTable(DescribeTableRequest.builder().tableName(NAME).build());
        verify(client).listTagsOfResource(ListTagsOfResourceRequest.builder().resourceArn(ARN).build());
        verifyNoMoreInteractions(client);
    }

    @Test void rejectsWrongArnBeforeTagLookup() {
        tableResponse(table().tableArn(ARN.replace(ACCOUNT, "000000000000")).build());
        assertThrows(IllegalStateException.class, () -> ManagedLabGuard.verifyTable(client, ACCOUNT, NAME, "productId"));
        verify(client, never()).listTagsOfResource(any(ListTagsOfResourceRequest.class));
    }

    @Test void rejectsWrongSchemaAndInactiveTable() {
        tableResponse(table().tableStatus(TableStatus.CREATING).build());
        assertThrows(IllegalStateException.class, () -> ManagedLabGuard.verifyTable(client, ACCOUNT, NAME, "productId"));
        tableResponse(table().build());
        assertThrows(IllegalStateException.class, () -> ManagedLabGuard.verifyTable(client, ACCOUNT, NAME, "orderId"));
    }

    @Test void rejectsMissingTags() {
        tableResponse(table().build());
        when(client.listTagsOfResource(any(ListTagsOfResourceRequest.class)))
                .thenReturn(ListTagsOfResourceResponse.builder().build());
        assertThrows(IllegalStateException.class, () -> ManagedLabGuard.verifyTable(client, ACCOUNT, NAME, "productId"));
    }

    @Test void checksAllTagPages() {
        tableResponse(table().build());
        when(client.listTagsOfResource(any(ListTagsOfResourceRequest.class)))
                .thenReturn(ListTagsOfResourceResponse.builder().nextToken("page2").build(),
                        ListTagsOfResourceResponse.builder().tags(tags()).build());
        assertDoesNotThrow(() -> ManagedLabGuard.verifyTable(client, ACCOUNT, NAME, "productId"));
        verify(client).listTagsOfResource(ListTagsOfResourceRequest.builder().resourceArn(ARN).nextToken("page2").build());
    }
}
