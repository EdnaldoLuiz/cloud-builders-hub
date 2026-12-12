package io.github.ednaldoluiz.blackfriday.config;

import java.net.URI;
import org.springframework.context.annotation.Bean;
import org.springframework.context.annotation.Configuration;
import org.springframework.context.annotation.Profile;
import org.springframework.core.env.Environment;
import software.amazon.awssdk.auth.credentials.AwsBasicCredentials;
import software.amazon.awssdk.auth.credentials.AwsCredentialsProvider;
import software.amazon.awssdk.auth.credentials.StaticCredentialsProvider;
import software.amazon.awssdk.regions.Region;
import software.amazon.awssdk.services.dynamodb.DynamoDbClient;
import software.amazon.awssdk.services.s3.presigner.S3Presigner;

@Configuration(proxyBeanMethods = false)
public class DynamoDbConfig {

    @Bean
    LabResources labResources(Environment environment) {
        return LabResources.from(environment);
    }

    @Bean
    @Profile("aws & !local")
    AwsCredentialsProvider managedCredentials(Environment environment) {
        return ManagedLabGuard.credentials(environment);
    }

    @Bean
    DynamoDbClient dynamoDbClient(Environment environment, LabResources resources,
                                  org.springframework.beans.factory.ObjectProvider<AwsCredentialsProvider> managedCredentials) {
        if (environment.matchesProfiles("local & !aws")) {
            return DynamoDbClient.builder()
                    .endpointOverride(URI.create("http://127.0.0.1:8000"))
                    .region(Region.US_EAST_1)
                    .credentialsProvider(StaticCredentialsProvider.create(
                            AwsBasicCredentials.create("local", "local")))
                    .build();
        }

        var credentials = managedCredentials.getObject();
        var client = ManagedLabGuard.client(credentials);
        try {
            ManagedLabGuard.verify(environment, resources, credentials, client);
            return client;
        } catch (RuntimeException failure) {
            client.close();
            throw failure;
        }
    }

    @Bean
    @Profile("aws & !local")
    S3Presigner s3Presigner(LabResources resources, AwsCredentialsProvider managedCredentials) {
        return S3Presigner.builder()
                .region(Region.US_EAST_1)
                .endpointOverride(URI.create("https://s3.us-east-1.amazonaws.com"))
                .credentialsProvider(managedCredentials)
                .build();
    }
}
