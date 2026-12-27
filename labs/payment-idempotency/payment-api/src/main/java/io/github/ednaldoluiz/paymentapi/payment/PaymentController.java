package io.github.ednaldoluiz.paymentapi.payment;

import jakarta.validation.Valid;
import jakarta.validation.constraints.NotBlank;
import jakarta.validation.constraints.Size;
import java.net.URI;
import org.springframework.http.HttpStatus;
import org.springframework.http.ResponseEntity;
import org.springframework.web.bind.annotation.GetMapping;
import org.springframework.web.bind.annotation.PathVariable;
import org.springframework.web.bind.annotation.PostMapping;
import org.springframework.web.bind.annotation.RequestBody;
import org.springframework.web.bind.annotation.RequestHeader;
import org.springframework.web.bind.annotation.RequestMapping;
import org.springframework.web.bind.annotation.RestController;
import org.springframework.web.server.ResponseStatusException;

@RestController
@RequestMapping("/api/payments")
public class PaymentController {

    private final PaymentStrategy strategy;
    private final PaymentChargeRepository charges;

    public PaymentController(PaymentStrategy strategy, PaymentChargeRepository charges) {
        this.strategy = strategy;
        this.charges = charges;
    }

    @PostMapping
    public ResponseEntity<PaymentCharge> pay(
            @RequestHeader("Idempotency-Key") @NotBlank @Size(max = 128) String intentKey,
            @Valid @RequestBody PaymentRequest request) {
        var charge = strategy.pay(intentKey, request);
        return ResponseEntity.created(URI.create("/api/payments/" + charge.chargeId())).body(charge);
    }

    @GetMapping("/{chargeId}")
    public PaymentCharge get(@PathVariable("chargeId") String chargeId) {
        return charges.findById(chargeId)
                .orElseThrow(() -> new ResponseStatusException(HttpStatus.NOT_FOUND, "Charge not found"));
    }
}
