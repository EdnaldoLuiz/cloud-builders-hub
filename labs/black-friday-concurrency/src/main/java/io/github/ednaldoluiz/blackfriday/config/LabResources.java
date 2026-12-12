package io.github.ednaldoluiz.blackfriday.config;

import org.springframework.core.env.Environment;

/** Resource selection for the disposable lab, not a general-purpose deployment configuration. */
public record LabResources(String productsTable, String ordersTable, String assetsBucket) {

    public static LabResources local() {
        return new LabResources("Products", "Orders", null);
    }

    public static LabResources from(Environment environment) {
        if (environment.matchesProfiles("local & !aws")) {
            return local();
        }
        if (!environment.matchesProfiles("aws & !local")) {
            throw new IllegalStateException("Select exactly one DynamoDB profile: local or aws");
        }
        if (!"true".equals(environment.getProperty("lab.aws.enabled"))) {
            throw new IllegalStateException("Managed lab requires LAB_AWS_ENABLED=true");
        }
        if (!"127.0.0.1".equals(environment.getProperty("server.address"))) {
            throw new IllegalStateException("Managed lab must bind to 127.0.0.1");
        }
        String name = environment.getProperty("lab.aws.name", "");
        if (!name.matches("[a-z][a-z0-9-]{1,29}") || name.endsWith("-")) {
            throw new IllegalStateException("Set a dedicated LAB_AWS_NAME (lowercase letters, digits and hyphens)");
        }
        String region = environment.getProperty("lab.aws.region", "");
        if (!"us-east-1".equals(region)) {
            throw new IllegalStateException("Managed lab requires LAB_AWS_REGION=us-east-1");
        }
        String products = environment.getProperty("lab.aws.products-table", "");
        String orders = environment.getProperty("lab.aws.orders-table", "");
        if (!products.equals(name + "-products") || !orders.equals(name + "-orders")) {
            throw new IllegalStateException("Set both dedicated lab table names explicitly");
        }
        String bucket = environment.getProperty("lab.aws.assets-bucket", "");
        if (!bucket.startsWith(name + "-") || !bucket.matches("[a-z0-9][a-z0-9-]{1,61}[a-z0-9]")) {
            throw new IllegalStateException("Set a dedicated LAB_AWS_ASSETS_BUCKET with the lab name prefix");
        }
        return new LabResources(products, orders, bucket);
    }
}
