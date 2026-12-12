package io.github.ednaldoluiz.blackfriday.experiments;

import java.util.HashMap;
import java.util.Map;
import org.junit.jupiter.api.Test;
import static org.junit.jupiter.api.Assertions.*;

class ManagedRunConfigTests {
    private Map<String, String> settings() {
        return new HashMap<>(Map.of(
                "LAB_AWS_RUN_CONFIRMED", "true", "LAB_AWS_ENABLED", "true",
                "LAB_AWS_NAME", "drop-lab", "LAB_AWS_REGION", "us-east-1",
                "LAB_AWS_PRODUCTS_TABLE", "drop-lab-products",
                "LAB_AWS_ORDERS_TABLE", "drop-lab-orders",
                "LAB_AWS_ASSETS_BUCKET", "drop-lab-assets-example",
                "LAB_AWS_EXPECTED_ACCOUNT_ID", "123456789012",
                "LAB_AWS_APP_PROFILE", "drop-lab-app"));
    }

    @Test void usesExplicitSettings() {
        var config = ManagedRunConfig.from(settings());
        assertEquals("drop-lab-products", config.resources().productsTable());
        assertEquals("drop-lab-app", config.environment().getProperty("lab.aws.app-profile"));
        assertTrue(config.environment().matchesProfiles("aws & !local"));
    }

    @Test void refusesMissingConfirmationOrProfile() {
        for (String key : new String[]{"LAB_AWS_RUN_CONFIRMED", "LAB_AWS_APP_PROFILE",
                "LAB_AWS_EXPECTED_ACCOUNT_ID", "LAB_AWS_ENABLED"}) {
            var values = settings();
            values.remove(key);
            assertThrows(IllegalStateException.class, () -> ManagedRunConfig.from(values));
        }
    }

    @Test void rejectsLocalOrForeignResources() {
        var values = settings();
        values.put("LAB_AWS_PRODUCTS_TABLE", "Products");
        assertThrows(IllegalStateException.class, () -> ManagedRunConfig.from(values));
    }
}
