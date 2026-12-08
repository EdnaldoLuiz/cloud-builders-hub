package io.github.ednaldoluiz.blackfriday.exception;

public class OutOfStockException extends RuntimeException {

    public OutOfStockException(String productId) {
        super("Product out of stock: " + productId);
    }
}
