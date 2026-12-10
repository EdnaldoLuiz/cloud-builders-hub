package io.github.ednaldoluiz.blackfriday.exception;

/** A transient or unresolved transaction outcome, not an inventory rejection. */
public class TemporaryPurchaseException extends RuntimeException {

    public TemporaryPurchaseException(String message, Throwable cause) {
        super(message, cause);
    }
}
