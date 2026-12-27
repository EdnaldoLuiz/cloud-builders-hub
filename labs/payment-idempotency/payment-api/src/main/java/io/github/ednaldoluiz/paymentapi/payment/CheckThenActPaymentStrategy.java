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
    private final ControlledRaceGate raceGate;

    CheckThenActPaymentStrategy(PaymentIntentRepository intents, PaymentChargeRepository charges,
                               MissingIntentHook hook, ControlledRaceGate raceGate) {
        this.intents = intents;
        this.charges = charges;
        this.hook = hook;
        this.raceGate = raceGate;
    }

    @Override
    public PaymentCharge pay(String intentKey, PaymentRequest request) {
        return pay(intentKey, request, LabFault.NONE);
    }

    @Override
    public PaymentCharge pay(String intentKey, PaymentRequest request, LabFault fault) {
        if (fault != LabFault.NONE && fault != LabFault.RACE_AFTER_LOOKUP) {
            return PaymentStrategy.super.pay(intentKey, request, fault);
        }
        var fingerprint = PaymentIntentRecord.fingerprint(request);
        var previous = intents.find(intentKey);
        if (previous.isPresent()) {
            return PaymentReplay.resolve(previous.get(), fingerprint, charges);
        }
        hook.afterLookupMiss(intentKey);
        if (fault == LabFault.RACE_AFTER_LOOKUP) raceGate.await(intentKey);
        var charge = new PaymentCharge(UUID.randomUUID().toString(), intentKey,
                request.amountMinor(), request.currency(), Instant.now());
        charges.insert(charge);
        intents.saveUnchecked(PaymentIntentRecord.of(charge, fingerprint));
        return charge;
    }
}
