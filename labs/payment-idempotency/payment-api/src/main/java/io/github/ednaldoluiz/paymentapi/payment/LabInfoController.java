package io.github.ednaldoluiz.paymentapi.payment;

import java.util.Map;
import org.springframework.beans.factory.annotation.Value;
import org.springframework.web.bind.annotation.GetMapping;
import org.springframework.web.bind.annotation.RestController;

@RestController
class LabInfoController {
    private final String strategy;
    private final boolean faultsEnabled;

    LabInfoController(@Value("${lab.payment.strategy}") String strategy,
                      @Value("${lab.faults.enabled}") boolean faultsEnabled) {
        this.strategy = strategy;
        this.faultsEnabled = faultsEnabled;
    }

    @GetMapping("/api/lab/info")
    Map<String, Object> info() {
        return Map.of("strategy", strategy, "faultsEnabled", faultsEnabled);
    }
}
