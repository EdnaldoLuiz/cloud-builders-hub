package io.github.ednaldoluiz.paymentapi.payment;

import org.springframework.http.HttpStatus;
import org.springframework.web.server.ResponseStatusException;

enum LabFault {
    NONE(null), BEFORE_PROVIDER_CHARGE("before-provider-charge"),
    AFTER_PROVIDER_CHARGE("after-provider-charge"),
    BEFORE_LOCAL_CONFIRMATION("before-local-confirmation"),
    AFTER_LOCAL_COMMIT("after-local-commit"),
    RACE_AFTER_LOOKUP("race-after-lookup"),
    PAUSE_BEFORE_LOCAL_CONFIRMATION("pause-before-local-confirmation");

    final String headerValue;
    LabFault(String headerValue) { this.headerValue = headerValue; }

    static LabFault parse(String value, boolean enabled) {
        if (value == null) return NONE;
        if (enabled) {
            for (var fault : values()) {
                if (value.equals(fault.headerValue)) return fault;
            }
        }
        throw new ResponseStatusException(HttpStatus.BAD_REQUEST, "Unsupported lab fault");
    }
}
