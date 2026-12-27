package io.github.ednaldoluiz.paymentapi.payment;

public interface PaymentStrategy {
    PaymentCharge pay(String intentKey, PaymentRequest request);
}
