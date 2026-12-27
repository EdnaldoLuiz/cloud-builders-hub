package io.github.ednaldoluiz.paymentprovider;

import org.junit.jupiter.api.Test;
import org.springframework.boot.test.context.SpringBootTest;
import org.springframework.test.context.ActiveProfiles;

@ActiveProfiles("managed")
@SpringBootTest(properties = "lab.dynamodb.run-prefix=PaymentIdemLab-00000000000000000000000000000000")
class ManagedPaymentProviderContextTests {
    // SDK client construction is offline; no credentials or network calls are needed.
    @Test
    void managedContextLoadsWithoutCallingAws() { }
}
