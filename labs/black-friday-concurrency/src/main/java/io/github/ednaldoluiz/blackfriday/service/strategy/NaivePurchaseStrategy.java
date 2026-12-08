package io.github.ednaldoluiz.blackfriday.service.strategy;

import io.github.ednaldoluiz.blackfriday.exception.OutOfStockException;
import io.github.ednaldoluiz.blackfriday.exception.ProductNotFoundException;
import io.github.ednaldoluiz.blackfriday.model.Order;
import io.github.ednaldoluiz.blackfriday.model.Product;
import io.github.ednaldoluiz.blackfriday.repository.OrderRepository;
import io.github.ednaldoluiz.blackfriday.repository.ProductRepository;
import java.time.Instant;
import java.util.UUID;
import org.springframework.boot.autoconfigure.condition.ConditionalOnProperty;
import org.springframework.stereotype.Component;

/**
 * Intentionally unsafe baseline: separate read, check, stock update and order write.
 */
@Component
@ConditionalOnProperty(name = "lab.purchase-strategy", havingValue = "naive")
public class NaivePurchaseStrategy implements PurchaseStrategy {

    private final ProductRepository productRepository;
    private final OrderRepository orderRepository;

    public NaivePurchaseStrategy(ProductRepository productRepository,
                                 OrderRepository orderRepository) {
        this.productRepository = productRepository;
        this.orderRepository = orderRepository;
    }

    @Override
    public Order purchase(String productId) {
        Product product = productRepository.findById(productId)
                .orElseThrow(() -> new ProductNotFoundException(productId));

        if (product.stock() <= 0) {
            throw new OutOfStockException(productId);
        }

        productRepository.updateStock(productId, product.stock() - 1);

        Order order = new Order(
                UUID.randomUUID().toString(),
                productId,
                Instant.now());

        orderRepository.save(order);

        return order;
    }
}
