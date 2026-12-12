package io.github.ednaldoluiz.blackfriday.experiments;

import io.github.ednaldoluiz.blackfriday.config.LabResources;
import io.github.ednaldoluiz.blackfriday.config.ManagedLabGuard;
import java.util.LinkedHashMap;
import java.util.Map;
import org.springframework.core.env.MapPropertySource;
import org.springframework.core.env.StandardEnvironment;

/** Test-only opt-in. No implicit switch based on an AWS environment variable. */
record ManagedRunConfig(LabResources resources, Map<String, Object> properties) {
    static ManagedRunConfig from(Map<String, String> values) {
        if (!"true".equals(values.get("LAB_AWS_RUN_CONFIRMED"))) {
            throw new IllegalStateException("Managed runner requires explicit LAB_AWS_RUN_CONFIRMED=true");
        }
        String profile = values.getOrDefault("LAB_AWS_APP_PROFILE", "");
        if (!profile.matches("[A-Za-z0-9_.@+-]{1,128}")) {
            throw new IllegalStateException("Managed runner requires a named application credential profile");
        }
        Map<String, Object> props = new LinkedHashMap<>();
        props.put("server.address", "127.0.0.1");
        for (String suffix : new String[]{"enabled", "name", "region", "products-table",
                "orders-table", "assets-bucket", "expected-account-id", "app-profile"}) {
            String key = "LAB_AWS_" + suffix.toUpperCase(java.util.Locale.ROOT).replace('-', '_');
            props.put("lab.aws." + suffix, values.getOrDefault(key, ""));
        }
        var env = environment(props);
        ManagedLabGuard.expectedAccount(env);
        return new ManagedRunConfig(LabResources.from(env), Map.copyOf(props));
    }

    StandardEnvironment environment() {
        return environment(properties);
    }

    private static StandardEnvironment environment(Map<String, Object> props) {
        var env = new StandardEnvironment();
        env.setActiveProfiles("aws");
        env.getPropertySources().addFirst(new MapPropertySource("managedRun", props));
        return env;
    }
}
