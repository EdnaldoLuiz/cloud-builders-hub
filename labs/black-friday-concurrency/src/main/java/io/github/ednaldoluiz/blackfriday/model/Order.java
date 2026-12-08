package io.github.ednaldoluiz.blackfriday.model;

import java.time.Instant;

public record Order(String orderId, String productId, Instant createdAt) {}
