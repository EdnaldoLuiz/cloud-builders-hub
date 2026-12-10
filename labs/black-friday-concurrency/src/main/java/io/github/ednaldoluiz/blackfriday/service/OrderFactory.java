package io.github.ednaldoluiz.blackfriday.service;

import io.github.ednaldoluiz.blackfriday.model.Order;
import java.time.Instant;
import java.util.UUID;
import org.springframework.stereotype.Component;

/** Creates a new order identity and timestamp for a purchase attempt. */
@Component
public class OrderFactory {

    public Order create(String productId) {
        return new Order(UUID.randomUUID().toString(), productId, Instant.now());
    }
}
