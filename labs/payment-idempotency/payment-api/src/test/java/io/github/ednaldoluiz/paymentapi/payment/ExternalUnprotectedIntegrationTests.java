package io.github.ednaldoluiz.paymentapi.payment;

import org.junit.jupiter.api.Test;
import org.junit.jupiter.api.condition.EnabledIfEnvironmentVariable;
import org.springframework.boot.test.context.SpringBootTest;
import org.springframework.test.context.ActiveProfiles;

@SpringBootTest(webEnvironment = SpringBootTest.WebEnvironment.RANDOM_PORT, properties = {
        "lab.payment.strategy=external-unprotected", "lab.faults.enabled=true"})
@ActiveProfiles("local")
@EnabledIfEnvironmentVariable(named = "RUN_DISTRIBUTED_TESTS", matches = "true")
class ExternalUnprotectedIntegrationTests extends DistributedPaymentTestSupport {
    @Test
    void failureBeforeChargeCanBeRecovered() throws Exception {
        verifyRecovery("before-provider-charge", 0, 1);
    }

    @Test
    void timeoutAfterChargeExposesProviderIdempotencyBoundary() throws Exception {
        verifyRecovery("after-provider-charge", 1, 2);
    }

    @Test
    void interruptionAfterProviderConfirmationLeavesPendingIntent() throws Exception {
        verifyRecovery("before-local-confirmation", 1, 2);
    }
}
