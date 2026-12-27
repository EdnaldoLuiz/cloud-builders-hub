package io.github.ednaldoluiz.paymentprovider;

import java.time.Instant;

public record ProviderCharge(String chargeId, String operationId, long amountMinor,
                             String currency, Instant createdAt) {
}
