package io.github.ednaldoluiz.blackfriday.experiments;

import io.github.ednaldoluiz.blackfriday.BlackFridayConcurrencyApplication;
import io.github.ednaldoluiz.blackfriday.model.Order;
import io.github.ednaldoluiz.blackfriday.config.LabResources;
import io.github.ednaldoluiz.blackfriday.repository.ProductRepository;
import io.github.ednaldoluiz.blackfriday.service.OrderFactory;
import java.time.Instant;
import org.springframework.boot.SpringApplication;
import org.springframework.boot.test.context.TestConfiguration;
import org.springframework.context.annotation.Bean;
import org.springframework.context.annotation.Primary;
import org.springframework.core.env.Environment;
import software.amazon.awssdk.services.dynamodb.DynamoDbClient;

/** Child-process entry point; only available on the test classpath. */
public final class ControlledServer {
    static final String COLLISION_ID = "experiment-collision-headphone-001";
    static final Instant COLLISION_TIME = Instant.parse("2026-01-01T00:00:00Z");

    public static void main(String[] args) {
        if (args.length != 4 && args.length != 5) {
            throw new IllegalArgumentException("Expected strategy, port, fixture mode, barrier port and optional environment");
        }
        String strategy = args[0];
        int port = Integer.parseInt(args[1]);
        String mode = args[2];
        int barrierPort = Integer.parseInt(args[3]);
        validate(strategy, port, mode, barrierPort);
        var app = mode.equals("none")
                ? new SpringApplication(BlackFridayConcurrencyApplication.class)
                : new SpringApplication(BlackFridayConcurrencyApplication.class, Fixtures.class);
        String environment = args.length == 5 ? args[4] : "local";
        if (!java.util.List.of("local", "aws").contains(environment)) {
            throw new IllegalArgumentException("Unknown controlled environment");
        }
        var arguments = new java.util.ArrayList<>(java.util.List.of(
                "--spring.profiles.active=" + environment, "--server.address=127.0.0.1",
                "--server.port=" + port, "--lab.purchase-strategy=" + strategy,
                "--lab.controlled.mode=" + mode, "--lab.controlled.barrier-port=" + barrierPort,
                "--spring.main.banner-mode=off"));
        if ("aws".equals(environment)) {
            ManagedRunConfig.from(System.getenv()).properties().forEach((key, value) ->
                    arguments.add("--" + key + "=" + value));
        }
        app.run(arguments.toArray(String[]::new));
        System.out.printf("CONTROLLED_READY pid=%d port=%d%n", ProcessHandle.current().pid(), port);
    }

    static void validate(String strategy, int port, String mode, int barrierPort) {
        if (port < 1 || port > 65535) {
            throw new IllegalArgumentException("Invalid application port");
        }
        boolean valid = switch (mode) {
            case "none" -> ("local-lock".equals(strategy) || "conditional".equals(strategy)
                    || "transactional".equals(strategy)) && barrierPort == 0;
            case "barrier" -> ("naive".equals(strategy) || "local-lock".equals(strategy))
                    && barrierPort > 0 && barrierPort <= 65535 && barrierPort != port;
            case "collision" -> ("conditional".equals(strategy) || "transactional".equals(strategy))
                    && barrierPort == 0;
            default -> false;
        };
        if (!valid) {
            throw new IllegalArgumentException("Unsupported controlled strategy/fixture combination");
        }
    }

    @TestConfiguration(proxyBeanMethods = false)
    static class Fixtures {
        @Bean
        @Primary
        ProductRepository controlledProducts(DynamoDbClient client, Environment env, LabResources resources) {
            if (!"barrier".equals(env.getRequiredProperty("lab.controlled.mode"))) {
                return new ProductRepository(client, resources);
            }
            int port = env.getRequiredProperty("server.port", Integer.class);
            int barrierPort = env.getRequiredProperty("lab.controlled.barrier-port", Integer.class);
            return new ProductRepository(client, resources) {
                @Override
                public void updateStock(String productId, int stock) {
                    if (!ConcurrentPurchaseRunner.PRODUCT.equals(productId) || stock != 0) {
                        throw new IllegalStateException("Controlled run requires the last headphone unit");
                    }
                    // Real strategy already read and checked stock. Absolute write = observed stock - 1.
                    ReadBarrier.arrive(barrierPort, port, stock + 1);
                    super.updateStock(productId, stock);
                }
            };
        }

        @Bean
        @Primary
        OrderFactory controlledOrderFactory(Environment env) {
            if (!"collision".equals(env.getRequiredProperty("lab.controlled.mode"))) {
                return new OrderFactory();
            }
            return new OrderFactory() {
                @Override
                public Order create(String productId) {
                    if (!ConcurrentPurchaseRunner.PRODUCT.equals(productId)) {
                        throw new IllegalStateException("Controlled collision requires headphone product");
                    }
                    return new Order(COLLISION_ID, productId, COLLISION_TIME.plusSeconds(1));
                }
            };
        }
    }
}
