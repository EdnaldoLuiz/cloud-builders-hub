package io.github.ednaldoluiz.blackfriday.service.strategy;

import io.github.ednaldoluiz.blackfriday.model.Order;
import io.github.ednaldoluiz.blackfriday.repository.PurchaseTransactionRepository;
import io.github.ednaldoluiz.blackfriday.service.OrderFactory;
import org.springframework.boot.autoconfigure.condition.ConditionalOnProperty;
import org.springframework.stereotype.Component;

/** Creates the order and decrements inventory in a single DynamoDB transaction. */
@Component
@ConditionalOnProperty(name = "lab.purchase-strategy", havingValue = "transactional")
public class TransactionalPurchaseStrategy implements PurchaseStrategy {

    private final PurchaseTransactionRepository transactions;
    private final OrderFactory orderFactory;

    public TransactionalPurchaseStrategy(PurchaseTransactionRepository transactions,
                                         OrderFactory orderFactory) {
        this.transactions = transactions;
        this.orderFactory = orderFactory;
    }

    @Override
    public Order purchase(String productId) {
        Order order = orderFactory.create(productId);
        transactions.save(order);
        return order;
    }
}
