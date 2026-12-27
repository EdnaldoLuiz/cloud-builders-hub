package io.github.ednaldoluiz.paymentapi.config;

import java.net.URI;
import org.springframework.beans.factory.annotation.Value;
import org.springframework.context.annotation.Bean;
import org.springframework.context.annotation.Configuration;
import org.springframework.context.annotation.Profile;
import software.amazon.awssdk.auth.credentials.EnvironmentVariableCredentialsProvider;
import software.amazon.awssdk.regions.Region;
import software.amazon.awssdk.services.dynamodb.DynamoDbClient;

@Configuration(proxyBeanMethods = false)
@Profile("managed")
class ManagedDynamoDbConfiguration {
    @Bean(destroyMethod = "close")
    DynamoDbClient dynamoDbClient(@Value("${lab.dynamodb.run-prefix}") String prefix) {
        if (!prefix.matches("PaymentIdemLab-[0-9a-f]{32}")) {
            throw new IllegalArgumentException("Managed lab requires a disposable table prefix");
        }
        return DynamoDbClient.builder()
                .region(Region.US_EAST_1)
                .endpointOverride(URI.create("https://dynamodb.us-east-1.amazonaws.com"))
                .credentialsProvider(EnvironmentVariableCredentialsProvider.create())
                .build();
    }
}
