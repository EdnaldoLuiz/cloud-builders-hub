package io.github.ednaldoluiz.paymentapi.payment;

import java.util.concurrent.ConcurrentHashMap;
import java.util.concurrent.CyclicBarrier;
import java.util.concurrent.TimeUnit;
import org.springframework.http.HttpStatus;
import org.springframework.stereotype.Component;
import org.springframework.web.server.ResponseStatusException;

/** Opt-in lab-only barrier. Exactly two callers must reach a missing-intent boundary. */
@Component
class ControlledRaceGate {
    private final ConcurrentHashMap<String, CyclicBarrier> gates = new ConcurrentHashMap<>();

    void await(String key) {
        var gate = gates.computeIfAbsent(key, ignored -> new CyclicBarrier(2));
        try {
            gate.await(10, TimeUnit.SECONDS);
        } catch (InterruptedException interrupted) {
            Thread.currentThread().interrupt();
            throw new ResponseStatusException(HttpStatus.SERVICE_UNAVAILABLE, "Race interrupted", interrupted);
        } catch (Exception failure) {
            throw new ResponseStatusException(HttpStatus.SERVICE_UNAVAILABLE, "Race barrier failed", failure);
        } finally {
            gates.remove(key, gate);
        }
    }
}
