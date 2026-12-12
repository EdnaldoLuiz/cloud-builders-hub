package io.github.ednaldoluiz.blackfriday.config;

import org.junit.jupiter.api.Test;
import org.springframework.mock.env.MockEnvironment;
import static org.junit.jupiter.api.Assertions.*;

class LabResourcesTests {

    private MockEnvironment aws() {
        var env = new MockEnvironment();
        env.setActiveProfiles("aws");
        return env.withProperty("lab.aws.enabled", "true")
                .withProperty("server.address", "127.0.0.1")
                .withProperty("lab.aws.region", "us-east-1")
                .withProperty("lab.aws.name", "drop-lab")
                .withProperty("lab.aws.products-table", "drop-lab-products")
                .withProperty("lab.aws.orders-table", "drop-lab-orders")
                .withProperty("lab.aws.assets-bucket", "drop-lab-assets-example");
    }

    @Test
    void localIgnoresManagedSettings() {
        var env = aws();
        env.setActiveProfiles("local");
        assertEquals(LabResources.local(), LabResources.from(env));
        assertEquals("Products", LabResources.from(env).productsTable());
        assertEquals("Orders", LabResources.from(env).ordersTable());
        assertNull(LabResources.from(env).assetsBucket());
    }

    @Test
    void acceptsOnlyExplicitDedicatedManagedResources() {
        assertEquals(new LabResources("drop-lab-products", "drop-lab-orders", "drop-lab-assets-example"),
                LabResources.from(aws()));
    }

    @Test
    void rejectsBothProfiles() {
        var env = aws();
        env.setActiveProfiles("local", "aws");
        assertThrows(IllegalStateException.class, () -> LabResources.from(env));
    }

    @Test
    void rejectsMissingEnvironmentProfile() {
        assertThrows(IllegalStateException.class, () -> LabResources.from(new MockEnvironment()));
    }

    @Test
    void rejectsMissingOptIn() {
        assertThrows(IllegalStateException.class,
                () -> LabResources.from(aws().withProperty("lab.aws.enabled", "false")));
    }

    @Test
    void rejectsUnexpectedRegionOrPublicBinding() {
        assertThrows(IllegalStateException.class,
                () -> LabResources.from(aws().withProperty("lab.aws.region", "sa-east-1")));
        assertThrows(IllegalStateException.class,
                () -> LabResources.from(aws().withProperty("server.address", "0.0.0.0")));
    }

    @Test
    void rejectsUnsafeOrMissingNames() {
        assertThrows(IllegalStateException.class,
                () -> LabResources.from(aws().withProperty("lab.aws.name", "")));
        assertThrows(IllegalStateException.class,
                () -> LabResources.from(aws().withProperty("lab.aws.products-table", "Products")));
        assertThrows(IllegalStateException.class,
                () -> LabResources.from(aws().withProperty("lab.aws.orders-table", "drop-lab-products")));
        assertThrows(IllegalStateException.class,
                () -> LabResources.from(aws().withProperty("lab.aws.orders-table", "")));
        assertThrows(IllegalStateException.class,
                () -> LabResources.from(aws().withProperty("lab.aws.assets-bucket", "unrelated-bucket")));
        assertThrows(IllegalStateException.class,
                () -> LabResources.from(aws().withProperty("lab.aws.assets-bucket", "drop-lab.bad")));
    }
}
