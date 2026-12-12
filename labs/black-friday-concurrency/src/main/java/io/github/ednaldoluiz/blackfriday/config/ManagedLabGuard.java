package io.github.ednaldoluiz.blackfriday.config;

import java.net.URI;
import java.time.Duration;
import java.util.HashMap;
import java.util.Map;
import org.springframework.core.env.Environment;
import software.amazon.awssdk.auth.credentials.AwsCredentialsProvider;
import software.amazon.awssdk.auth.credentials.InstanceProfileCredentialsProvider;
import software.amazon.awssdk.auth.credentials.ProfileCredentialsProvider;
import software.amazon.awssdk.regions.Region;
import software.amazon.awssdk.services.dynamodb.DynamoDbClient;
import software.amazon.awssdk.services.dynamodb.model.*;
import software.amazon.awssdk.services.sts.StsClient;

/** Read-only managed-lab preflight. IAM remains the actual authorization boundary. */
public final class ManagedLabGuard {
    private static final Map<String, String> REQUIRED_TAGS = Map.of(
            "Project", "black-friday-experiment", "Application", "drop",
            "Environment", "lab", "ManagedBy", "terraform", "Temporary", "true");

    private ManagedLabGuard() {}

    public static String expectedAccount(Environment env) {
        String account = env.getProperty("lab.aws.expected-account-id", "");
        if (!account.matches("[0-9]{12}")) {
            throw new IllegalStateException("Set LAB_AWS_EXPECTED_ACCOUNT_ID to the authorized account");
        }
        return account;
    }

    public static AwsCredentialsProvider credentials(Environment env) {
        String profile = env.getProperty("lab.aws.app-profile", "");
        // For local managed runs require an explicit profile. The empty form is
        // reserved for EC2, which must obtain instance-role credentials from IMDS.
        return profile.isBlank() ? InstanceProfileCredentialsProvider.create()
                : ProfileCredentialsProvider.create(profile);
    }

    public static DynamoDbClient client(AwsCredentialsProvider credentials) {
        return DynamoDbClient.builder().region(Region.US_EAST_1)
                .endpointOverride(URI.create("https://dynamodb.us-east-1.amazonaws.com"))
                .credentialsProvider(credentials)
                .overrideConfiguration(c -> c.apiCallTimeout(Duration.ofSeconds(12)))
                .build();
    }

    public static void verify(Environment env, LabResources resources,
                              AwsCredentialsProvider credentials, DynamoDbClient client) {
        String account = expectedAccount(env);
        try (var sts = StsClient.builder().region(Region.US_EAST_1)
                .endpointOverride(URI.create("https://sts.us-east-1.amazonaws.com"))
                .credentialsProvider(credentials)
                .overrideConfiguration(c -> c.apiCallTimeout(Duration.ofSeconds(12))).build()) {
            verifyAccount(account, sts.getCallerIdentity().account());
        }
        verifyTable(client, account, resources.productsTable(), "productId");
        verifyTable(client, account, resources.ordersTable(), "orderId");
    }

    static void verifyAccount(String expected, String actual) {
        if (!expected.matches("[0-9]{12}") || !expected.equals(actual)) {
            throw new IllegalStateException("Managed lab account mismatch; no workload authorized");
        }
    }

    static void verifyTable(DynamoDbClient client, String account, String name, String partitionKey) {
        var table = client.describeTable(DescribeTableRequest.builder().tableName(name).build()).table();
        String arn = "arn:aws:dynamodb:us-east-1:" + account + ":table/" + name;
        if (table == null || !arn.equals(table.tableArn()) || !name.equals(table.tableName())
                || table.tableStatus() != TableStatus.ACTIVE
                || table.billingModeSummary() == null
                || table.billingModeSummary().billingMode() != BillingMode.PAY_PER_REQUEST
                || table.keySchema().size() != 1
                || !partitionKey.equals(table.keySchema().getFirst().attributeName())
                || table.keySchema().getFirst().keyType() != KeyType.HASH
                || table.attributeDefinitions().size() != 1
                || !partitionKey.equals(table.attributeDefinitions().getFirst().attributeName())
                || table.attributeDefinitions().getFirst().attributeType() != ScalarAttributeType.S
                || !table.globalSecondaryIndexes().isEmpty() || !table.localSecondaryIndexes().isEmpty()) {
            throw new IllegalStateException("Managed table identity or schema mismatch: " + name);
        }
        Map<String, String> tags = new HashMap<>();
        String token = null;
        // Bounded pagination; reject unexpected/missing ownership tags.
        for (int page = 0; page < 20; page++) {
            var response = client.listTagsOfResource(ListTagsOfResourceRequest.builder()
                    .resourceArn(arn).nextToken(token).build());
            for (var tag : response.tags()) {
                if (tags.putIfAbsent(tag.key(), tag.value()) != null) {
                    throw new IllegalStateException("Duplicate resource tag");
                }
            }
            token = response.nextToken();
            if (token == null || token.isBlank()) {
                if (!tags.entrySet().containsAll(REQUIRED_TAGS.entrySet())) {
                    throw new IllegalStateException("Missing managed lab ownership tags: " + name);
                }
                return;
            }
        }
        throw new IllegalStateException("Resource tag pagination exceeded guard limit");
    }
}
