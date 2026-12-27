package io.github.ednaldoluiz.paymentapi.payment;

import java.time.Instant;
import java.util.UUID;
import org.springframework.stereotype.Service;
import org.springframework.boot.autoconfigure.condition.ConditionalOnProperty;

/**
 * Deliberately unsafe S01 baseline: the key is recorded for observation,
 * but it does not prevent independent charges for repeated requests.
 */
@Service
@ConditionalOnProperty(name = "lab.payment.strategy", havingValue = "naive")
public class NaivePaymentStrategy implements PaymentStrategy {

    private final PaymentChargeRepository charges;

    public NaivePaymentStrategy(PaymentChargeRepository charges) {
        this.charges = charges;
    }

    @Override
    public PaymentCharge pay(String intentKey, PaymentRequest request) {
        var charge = new PaymentCharge(
                UUID.randomUUID().toString(),
                intentKey,
                request.amountMinor(),
                request.currency(),
                Instant.now());
        charges.insert(charge);
        return charge;
    }
}
