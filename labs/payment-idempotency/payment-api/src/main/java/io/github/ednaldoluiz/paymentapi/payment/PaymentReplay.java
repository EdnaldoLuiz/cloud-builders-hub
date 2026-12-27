package io.github.ednaldoluiz.paymentapi.payment;

import org.springframework.http.HttpStatus;
import org.springframework.web.server.ResponseStatusException;

final class PaymentReplay {

    private PaymentReplay() {
    }

    static PaymentCharge resolve(PaymentIntentRecord intent, String fingerprint,
                                 PaymentChargeRepository charges) {
        if (!intent.fingerprint().equals(fingerprint)) {
            throw new ResponseStatusException(HttpStatus.UNPROCESSABLE_CONTENT,
                    "Idempotency key was already used with a different payment payload");
        }
        return charges.findById(intent.chargeId())
                .orElseThrow(() -> new IllegalStateException("Intent points to a missing charge"));
    }
}
