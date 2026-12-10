package io.github.ednaldoluiz.blackfriday.service.strategy;

import io.github.ednaldoluiz.blackfriday.model.Order;
import io.github.ednaldoluiz.blackfriday.repository.OrderRepository;
import io.github.ednaldoluiz.blackfriday.repository.ProductRepository;
import io.github.ednaldoluiz.blackfriday.service.OrderFactory;
import org.springframework.boot.autoconfigure.condition.ConditionalOnProperty;
import org.springframework.stereotype.Component;

/**
 * Protects stock through a conditional atomic update in DynamoDB.
 * Order creation remains a separate write: no cross-item atomicity.
 */
@Component
@ConditionalOnProperty(name = "lab.purchase-strategy", havingValue = "conditional")
public class ConditionalPurchaseStrategy implements PurchaseStrategy {

    private final ProductRepository productRepository;
    private final OrderRepository orderRepository;
    private final OrderFactory orderFactory;

    public ConditionalPurchaseStrategy(ProductRepository productRepository,
                                       OrderRepository orderRepository,
                                       OrderFactory orderFactory) {
        this.productRepository = productRepository;
        this.orderRepository = orderRepository;
        this.orderFactory = orderFactory;
    }

    @Override
    public Order purchase(String productId) {
        Order order = orderFactory.create(productId);
        productRepository.decrementStockIfAvailable(productId);
        orderRepository.save(order);
        return order;
    }
}
