package io.github.ednaldoluiz.paymentapi.payment;

import java.time.Instant;
import java.util.UUID;
import org.springframework.boot.autoconfigure.condition.ConditionalOnProperty;
import org.springframework.stereotype.Service;

/** S02: a consistent pre-check is not an atomic claim of the payment intent. */
@Service
@ConditionalOnProperty(name = "lab.payment.strategy", havingValue = "check-then-act")
public class CheckThenActPaymentStrategy implements PaymentStrategy {

    private final PaymentIntentRepository intents;
    private final PaymentChargeRepository charges;
    private final MissingIntentHook hook;

    CheckThenActPaymentStrategy(PaymentIntentRepository intents, PaymentChargeRepository charges,
                               MissingIntentHook hook) {
        this.intents = intents;
        this.charges = charges;
        this.hook = hook;
    }

    @Override
    public PaymentCharge pay(String intentKey, PaymentRequest request) {
        var fingerprint = PaymentIntentRecord.fingerprint(request);
        var previous = intents.find(intentKey);
        if (previous.isPresent()) {
            return PaymentReplay.resolve(previous.get(), fingerprint, charges);
        }
        hook.afterLookupMiss(intentKey);
        var charge = new PaymentCharge(UUID.randomUUID().toString(), intentKey,
                request.amountMinor(), request.currency(), Instant.now());
        charges.insert(charge);
        intents.saveUnchecked(PaymentIntentRecord.of(charge, fingerprint));
        return charge;
    }
}
