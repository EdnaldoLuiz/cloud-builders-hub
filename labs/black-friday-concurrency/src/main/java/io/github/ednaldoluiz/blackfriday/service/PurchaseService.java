package io.github.ednaldoluiz.blackfriday.service;

import io.github.ednaldoluiz.blackfriday.model.Order;
import io.github.ednaldoluiz.blackfriday.service.strategy.PurchaseStrategy;
import org.springframework.stereotype.Service;

@Service
public class PurchaseService {

    private final PurchaseStrategy purchaseStrategy;

    public PurchaseService(PurchaseStrategy purchaseStrategy) {
        this.purchaseStrategy = purchaseStrategy;
    }

    public Order purchase(String productId) {
        return purchaseStrategy.purchase(productId);
    }
}
