package io.github.ednaldoluiz.blackfriday;

import org.junit.jupiter.api.Test;
import io.github.ednaldoluiz.blackfriday.service.strategy.PurchaseStrategy;
import io.github.ednaldoluiz.blackfriday.service.strategy.TransactionalPurchaseStrategy;
import org.springframework.beans.factory.annotation.Autowired;

import static org.junit.jupiter.api.Assertions.assertInstanceOf;
import org.springframework.boot.test.context.SpringBootTest;
import org.springframework.test.context.ActiveProfiles;

@SpringBootTest
@ActiveProfiles("local")
class BlackFridayConcurrencyApplicationTests {

    @Autowired
    private PurchaseStrategy strategy;

    @Test
    void defaultsToTransactionalStrategy() {
        assertInstanceOf(TransactionalPurchaseStrategy.class, strategy);
    }

    @Test
    void contextLoads() {
    }
}
