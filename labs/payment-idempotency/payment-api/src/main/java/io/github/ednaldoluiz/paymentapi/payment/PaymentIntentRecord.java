package io.github.ednaldoluiz.paymentapi.payment;

/** A completed local intent, paired with its original charge and canonical request fingerprint. */
record PaymentIntentRecord(String intentKey, String fingerprint, String chargeId) {

    static String fingerprint(PaymentRequest request) {
        // The complete accepted business payload is a positive integer amount and a fixed currency.
        // Compare canonical domain values, rather than raw JSON or a hash of the request.
        return request.currency() + ":" + request.amountMinor();
    }

    static PaymentIntentRecord of(PaymentCharge charge, String fingerprint) {
        return new PaymentIntentRecord(charge.intentKey(), fingerprint, charge.chargeId());
    }
}
