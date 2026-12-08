package io.github.ednaldoluiz.blackfriday.service.strategy;

import io.github.ednaldoluiz.blackfriday.model.Order;

public interface PurchaseStrategy {

    Order purchase(String productId);
}
