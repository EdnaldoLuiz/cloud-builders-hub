package io.github.ednaldoluiz.blackfriday.dto;

import jakarta.validation.constraints.NotBlank;

public record PurchaseRequest(
        @NotBlank(message = "productId must not be blank") String productId
) {}
