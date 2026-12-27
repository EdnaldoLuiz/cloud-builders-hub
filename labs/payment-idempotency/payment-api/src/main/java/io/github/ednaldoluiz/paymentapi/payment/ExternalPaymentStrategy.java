package io.github.ednaldoluiz.paymentapi.payment;

import java.util.UUID;
import org.springframework.http.HttpStatus;
import org.springframework.web.server.ResponseStatusException;
import software.amazon.awssdk.services.dynamodb.model.ConditionalCheckFailedException;
import software.amazon.awssdk.services.dynamodb.model.TransactionCanceledException;

/** The local workflow is identical for S04 and S05; only provider-side deduplication differs. */
class ExternalPaymentStrategy implements PaymentStrategy {
    private final ExternalIntentRepository intents;
    private final PaymentChargeRepository charges;
    private final ProviderClient provider;
    private final boolean protectedProvider;

    ExternalPaymentStrategy(ExternalIntentRepository intents, PaymentChargeRepository charges,
                            ProviderClient provider, boolean protectedProvider) {
        this.intents = intents;
        this.charges = charges;
        this.provider = provider;
        this.protectedProvider = protectedProvider;
    }

    @Override
    public PaymentCharge pay(String key, PaymentRequest request) {
        return pay(key, request, LabFault.NONE);
    }

    @Override
    public PaymentCharge pay(String key, PaymentRequest request, LabFault fault) {
        if (fault == LabFault.RACE_AFTER_LOOKUP) {
            throw new ResponseStatusException(HttpStatus.BAD_REQUEST, "Race gate is for local strategies");
        }
        String mode = protectedProvider ? "protected" : "unprotected";
        String fingerprint = PaymentIntentRecord.fingerprint(request);
        ExternalIntent intent = intents.find(key).orElseGet(() -> {
            var candidate = new ExternalIntent(key, fingerprint, UUID.randomUUID().toString(),
                    mode, "PENDING", null);
            try {
                intents.claim(candidate);
                return candidate;
            } catch (ConditionalCheckFailedException race) {
                return intents.find(key).orElseThrow();
            }
        });

        if (!fingerprint.equals(intent.fingerprint()) || !mode.equals(intent.mode())) {
            throw new ResponseStatusException(HttpStatus.UNPROCESSABLE_CONTENT, "Intent payload or strategy changed");
        }
        if (intent.succeeded()) return replay(intent);

        // No transaction is held across this HTTP call. The provider key was durably stored first.
        var remote = provider.charge(intent, request, protectedProvider, fault);
        if (fault == LabFault.PAUSE_BEFORE_LOCAL_CONFIRMATION) {
            // The external runner owns the API process and kills it at this exact boundary.
            // Without the runner the pause is bounded, then returns an injected failure.
            System.out.println("PAYMENT_LAB_PAUSED_BEFORE_CONFIRMATION " + key);
            System.out.flush();
            try {
                Thread.sleep(30000);
            } catch (InterruptedException interrupted) {
                Thread.currentThread().interrupt();
            }
            throw new ResponseStatusException(HttpStatus.SERVICE_UNAVAILABLE, "Injected pause expired");
        }
        if (fault == LabFault.BEFORE_LOCAL_CONFIRMATION) {
            throw new ResponseStatusException(HttpStatus.SERVICE_UNAVAILABLE,
                    "Injected interruption before persisting provider confirmation");
        }
        var receipt = new PaymentCharge(remote.chargeId(), key,
                remote.amountMinor(), remote.currency(), remote.createdAt());
        try {
            intents.complete(intent, receipt);
            return receipt;
        } catch (TransactionCanceledException conflict) {
            var current = intents.find(key).orElseThrow();
            if (current.succeeded()) return replay(current);
            throw new ResponseStatusException(HttpStatus.SERVICE_UNAVAILABLE,
                    "Local confirmation unresolved", conflict);
        }
    }

    private PaymentCharge replay(ExternalIntent intent) {
        return charges.findById(intent.chargeId()).orElseThrow();
    }
}
