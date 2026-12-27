package io.github.ednaldoluiz.paymentapi.payment;

record ExternalIntent(String intentKey, String fingerprint, String providerKey,
                      String mode, String state, String chargeId) {
    boolean succeeded() {
        return "SUCCEEDED".equals(state);
    }
}
