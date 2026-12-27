package io.github.ednaldoluiz.paymentapi.payment;

import jakarta.validation.constraints.NotNull;
import jakarta.validation.constraints.Pattern;
import jakarta.validation.constraints.Positive;

public record PaymentRequest(
        @NotNull @Positive Long amountMinor,
        @NotNull @Pattern(regexp = "USD") String currency
) {
}
