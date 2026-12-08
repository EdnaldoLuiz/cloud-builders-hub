package io.github.ednaldoluiz.blackfriday.config;

import java.net.URI;
import org.springframework.context.annotation.Bean;
import org.springframework.context.annotation.Configuration;
import org.springframework.core.env.Environment;
import software.amazon.awssdk.auth.credentials.AwsBasicCredentials;
import software.amazon.awssdk.auth.credentials.StaticCredentialsProvider;
import software.amazon.awssdk.regions.Region;
import software.amazon.awssdk.services.dynamodb.DynamoDbClient;

@Configuration(proxyBeanMethods = false)
public class DynamoDbConfig {

    @Bean
    DynamoDbClient dynamoDbClient(Environment environment) {
        if (environment.matchesProfiles("local & !aws")) {
            return DynamoDbClient.builder()
                    .endpointOverride(URI.create("http://127.0.0.1:8000"))
                    .region(Region.US_EAST_1)
                    .credentialsProvider(StaticCredentialsProvider.create(
                            AwsBasicCredentials.create("local", "local")))
                    .build();
        }

        if (environment.matchesProfiles("aws & !local")) {
            // The SDK resolves the region and credentials using its default chains.
            return DynamoDbClient.create();
        }

        throw new IllegalStateException("Select exactly one DynamoDB profile: local or aws");
    }
}
