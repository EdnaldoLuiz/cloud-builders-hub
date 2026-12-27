package io.github.ednaldoluiz.paymentapi.payment;

import java.time.Instant;

public record PaymentCharge(
        String chargeId,
        String intentKey,
        long amountMinor,
        String currency,
        Instant createdAt
) {
}
