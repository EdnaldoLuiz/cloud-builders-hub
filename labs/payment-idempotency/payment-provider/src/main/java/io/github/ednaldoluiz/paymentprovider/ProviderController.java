package io.github.ednaldoluiz.paymentprovider;

import jakarta.validation.Valid;
import jakarta.validation.constraints.NotBlank;
import jakarta.validation.constraints.NotNull;
import jakarta.validation.constraints.Pattern;
import jakarta.validation.constraints.Positive;
import jakarta.validation.constraints.Size;
import java.time.Instant;
import java.util.UUID;
import org.springframework.beans.factory.annotation.Value;
import org.springframework.http.HttpStatus;
import org.springframework.http.ResponseEntity;
import org.springframework.web.bind.annotation.*;
import org.springframework.web.server.ResponseStatusException;
import software.amazon.awssdk.services.dynamodb.model.ConditionalCheckFailedException;

@RestController
@RequestMapping("/internal")
class ProviderController {
    private final ProviderChargeRepository charges;
    private final boolean faultsEnabled;

    ProviderController(ProviderChargeRepository charges, @Value("${lab.faults.enabled}") boolean faultsEnabled) {
        this.charges = charges;
        this.faultsEnabled = faultsEnabled;
    }

    @GetMapping("/health")
    ResponseEntity<Void> health() {
        return ResponseEntity.ok().build();
    }

    @PostMapping("/charges")
    ResponseEntity<ProviderCharge> charge(@Valid @RequestBody ChargeRequest request,
            @RequestHeader(value = "Idempotency-Key", required = false)
            @Pattern(regexp = "[a-f0-9-]{36}") String key,
            @RequestHeader(value = "X-Lab-Fault", required = false) String fault) {
        if (fault != null && (!faultsEnabled ||
                !("before-provider-charge".equals(fault) || "after-provider-charge".equals(fault)))) {
            throw new ResponseStatusException(HttpStatus.BAD_REQUEST, "Unsupported lab fault");
        }
        System.out.println("PAYMENT_LAB_PROVIDER_CALL " + request.operationId());
        System.out.flush();
        if ("before-provider-charge".equals(fault)) {
            throw new ResponseStatusException(HttpStatus.SERVICE_UNAVAILABLE, "Injected pre-charge failure");
        }

        // In the protected mode the identity IS the primary key of the charge record.
        // The effect and the idempotency claim cannot be written separately.
        String chargeId = key == null ? "charge-" + UUID.randomUUID() : "idem-" + key;
        var charge = new ProviderCharge(chargeId, request.operationId(), request.amountMinor(),
                request.currency(), Instant.now());
        try {
            charges.insert(charge);
        } catch (ConditionalCheckFailedException conflict) {
            if (key == null) throw conflict;
            charge = charges.find(chargeId).orElseThrow();
            if (!charge.operationId().equals(request.operationId())
                    || charge.amountMinor() != request.amountMinor()
                    || !charge.currency().equals(request.currency())) {
                throw new ResponseStatusException(HttpStatus.UNPROCESSABLE_CONTENT,
                        "Provider key reused with incompatible payload");
            }
        }
        if ("after-provider-charge".equals(fault)) {
            // The caller's configured read timeout is shorter than this delay.
            try {
                Thread.sleep(4000);
            } catch (InterruptedException interrupted) {
                Thread.currentThread().interrupt();
                throw new ResponseStatusException(HttpStatus.SERVICE_UNAVAILABLE, "Interrupted");
            }
        }
        return ResponseEntity.status(HttpStatus.CREATED).body(charge);
    }

    public record ChargeRequest(@NotBlank @Size(max = 128) String operationId,
                                @NotNull @Positive Long amountMinor,
                                @NotNull @Pattern(regexp = "USD") String currency) {
    }
}
