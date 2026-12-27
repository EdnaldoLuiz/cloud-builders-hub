package io.github.ednaldoluiz.paymentapi.payment;

/**
 * Lab test seam: called after an intent lookup misses, before any write.
 * The default implementation is a no-op, and no HTTP parameter controls it.
 */
@FunctionalInterface
interface MissingIntentHook {
    void afterLookupMiss(String intentKey);
}
