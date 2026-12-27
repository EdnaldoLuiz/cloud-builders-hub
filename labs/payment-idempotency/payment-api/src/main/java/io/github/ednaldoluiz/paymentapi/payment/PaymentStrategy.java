package io.github.ednaldoluiz.paymentapi.payment;

import org.springframework.http.HttpStatus;
import org.springframework.web.server.ResponseStatusException;

public interface PaymentStrategy {
    PaymentCharge pay(String intentKey, PaymentRequest request);

    default PaymentCharge pay(String intentKey, PaymentRequest request, LabFault fault) {
        if (fault != LabFault.NONE) {
            throw new ResponseStatusException(HttpStatus.BAD_REQUEST, "Fault requires an external strategy");
        }
        return pay(intentKey, request);
    }
}
