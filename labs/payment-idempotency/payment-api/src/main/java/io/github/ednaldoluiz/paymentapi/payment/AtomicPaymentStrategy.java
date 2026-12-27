package io.github.ednaldoluiz.paymentapi.payment;

import java.time.Instant;
import java.util.UUID;
import java.util.concurrent.ThreadLocalRandom;
import org.springframework.boot.autoconfigure.condition.ConditionalOnProperty;
import org.springframework.http.HttpStatus;
import org.springframework.stereotype.Service;
import org.springframework.web.server.ResponseStatusException;
import software.amazon.awssdk.services.dynamodb.model.TransactionCanceledException;

/** S03: claim the intent and create the local charge in the same DynamoDB transaction. */
@Service
@ConditionalOnProperty(name = "lab.payment.strategy", havingValue = "atomic")
public class AtomicPaymentStrategy implements PaymentStrategy {

    private static final int MAX_ATTEMPTS = 4;
    private final PaymentIntentRepository intents;
    private final PaymentChargeRepository charges;
    private final MissingIntentHook hook;
    private final ControlledRaceGate raceGate;

    AtomicPaymentStrategy(PaymentIntentRepository intents, PaymentChargeRepository charges,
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
        String fingerprint = PaymentIntentRecord.fingerprint(request);
        var previous = intents.find(intentKey);
        if (previous.isPresent()) {
            return PaymentReplay.resolve(previous.get(), fingerprint, charges);
        }

        hook.afterLookupMiss(intentKey);
        if (fault == LabFault.RACE_AFTER_LOOKUP) raceGate.await(intentKey);
        var charge = new PaymentCharge(UUID.randomUUID().toString(), intentKey,
                request.amountMinor(), request.currency(), Instant.now());
        var intent = PaymentIntentRecord.of(charge, fingerprint);
        // Preserve the same transaction token and payload for every application-level retry.
        for (int attempt = 1; attempt <= MAX_ATTEMPTS; attempt++) {
            try {
                intents.insertAtomically(intent, charge);
                return charge;
            } catch (TransactionCanceledException failure) {
                // A different caller may have won the claim. Read the authoritative record.
                var winner = intents.find(intentKey);
                if (winner.isPresent()) {
                    return PaymentReplay.resolve(winner.get(), fingerprint, charges);
                }
                // Retry only recognized contention; do not turn unrelated cancellations
                // or conditional failures on the charge item into a false replay.
                if (!isContention(failure)) {
                    throw failure;
                }
                if (attempt == MAX_ATTEMPTS) {
                    throw unavailable(failure);
                }
                waitBeforeRetry(attempt);
            }
        }
        throw new IllegalStateException("Unreachable retry loop");
    }

    private static boolean isContention(TransactionCanceledException failure) {
        var reasons = failure.cancellationReasons();
        if (reasons.isEmpty()) {
            return false;
        }
        boolean retryable = false;
        for (int i = 0; i < reasons.size(); i++) {
            String code = reasons.get(i).code();
            if ("TransactionConflict".equals(code)
                    || (i == 0 && "ConditionalCheckFailed".equals(code))) {
                retryable = true;
            } else if (code != null && !"None".equals(code)) {
                return false;
            }
        }
        return retryable;
    }

    private static void waitBeforeRetry(int attempt) {
        try {
            Thread.sleep(ThreadLocalRandom.current().nextLong(5L * attempt, 20L * attempt + 1));
        } catch (InterruptedException interrupted) {
            Thread.currentThread().interrupt();
            throw unavailable(interrupted);
        }
    }

    private static ResponseStatusException unavailable(Throwable cause) {
        return new ResponseStatusException(HttpStatus.SERVICE_UNAVAILABLE,
                "Payment outcome unresolved; retry with the same idempotency key", cause);
    }
}
