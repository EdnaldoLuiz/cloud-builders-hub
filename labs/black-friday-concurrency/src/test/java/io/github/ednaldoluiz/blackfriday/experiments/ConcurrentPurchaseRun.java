package io.github.ednaldoluiz.blackfriday.experiments;

import java.util.Arrays;
import org.junit.jupiter.api.Test;

/**
 * Explicitly selected manual workload, not a default Surefire test class.
 * Confirmation is mandatory even when selected explicitly.
 */
class ConcurrentPurchaseRun {

    @Test
    void run() throws Exception {
        if (!"true".equals(System.getProperty("lab.runner.confirm"))) {
            throw new IllegalArgumentException("Prepare dedicated data and set -Dlab.runner.confirm=true");
        }
        var config = new ConcurrentPurchaseRunner.Config(
                System.getProperty("lab.runner.strategy", ""),
                Integer.parseInt(System.getProperty("lab.runner.attempts", "0")),
                Arrays.stream(System.getProperty("lab.runner.ports", "").split(",", -1))
                        .map(String::trim).map(Integer::parseInt).toList());
        new ConcurrentPurchaseRunner().execute(config).print();
    }
}
