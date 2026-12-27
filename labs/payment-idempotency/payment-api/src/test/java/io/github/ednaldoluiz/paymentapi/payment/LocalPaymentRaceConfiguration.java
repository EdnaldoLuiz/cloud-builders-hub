package io.github.ednaldoluiz.paymentapi.payment;

import java.util.concurrent.ConcurrentHashMap;
import java.util.concurrent.CyclicBarrier;
import java.util.concurrent.TimeUnit;
import org.springframework.boot.test.context.TestConfiguration;
import org.springframework.context.annotation.Bean;
import org.springframework.context.annotation.Primary;

@TestConfiguration(proxyBeanMethods = false)
class LocalPaymentRaceConfiguration {

    @Bean
    @Primary
    RaceGate raceGate() {
        return new RaceGate();
    }

    static final class RaceGate implements MissingIntentHook {
        private final ConcurrentHashMap<String, CyclicBarrier> gates = new ConcurrentHashMap<>();

        void arm(String key) {
            gates.put(key, new CyclicBarrier(2));
        }

        void disarm(String key) {
            gates.remove(key);
        }

        @Override
        public void afterLookupMiss(String intentKey) {
            var gate = gates.get(intentKey);
            if (gate == null) {
                return;
            }
            try {
                gate.await(10, TimeUnit.SECONDS);
            } catch (InterruptedException interrupted) {
                Thread.currentThread().interrupt();
                throw new IllegalStateException("Race synchronization interrupted", interrupted);
            } catch (Exception failure) {
                throw new IllegalStateException("Both requests did not reach the lookup boundary", failure);
            }
        }
    }
}
