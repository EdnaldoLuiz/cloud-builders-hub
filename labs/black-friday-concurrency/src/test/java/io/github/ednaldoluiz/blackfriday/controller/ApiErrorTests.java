package io.github.ednaldoluiz.blackfriday.controller;

import io.github.ednaldoluiz.blackfriday.exception.GlobalExceptionHandler;
import io.github.ednaldoluiz.blackfriday.exception.TemporaryPurchaseException;
import io.github.ednaldoluiz.blackfriday.service.OrderService;
import io.github.ednaldoluiz.blackfriday.service.PurchaseService;
import org.junit.jupiter.api.BeforeEach;
import org.junit.jupiter.api.Test;
import org.springframework.http.MediaType;
import org.springframework.test.web.servlet.MockMvc;
import org.springframework.test.web.servlet.setup.MockMvcBuilders;
import software.amazon.awssdk.services.dynamodb.model.ConditionalCheckFailedException;
import software.amazon.awssdk.services.dynamodb.model.DynamoDbException;

import static org.mockito.Mockito.mock;
import static org.mockito.Mockito.when;
import static org.springframework.test.web.servlet.request.MockMvcRequestBuilders.post;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.jsonPath;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.status;

class ApiErrorTests {

    private PurchaseService purchases;
    private MockMvc mvc;

    @BeforeEach
    void setUp() {
        purchases = mock(PurchaseService.class);
        mvc = MockMvcBuilders.standaloneSetup(new OrderController(purchases, mock(OrderService.class)))
                .setControllerAdvice(new GlobalExceptionHandler())
                .build();
    }

    @Test
    void mapsTransientDatabaseFailureTo503() throws Exception {
        when(purchases.purchase("test")).thenThrow(
                DynamoDbException.builder().statusCode(503).message("private detail").build());

        mvc.perform(post("/api/orders").contentType(MediaType.APPLICATION_JSON)
                        .content("{\"productId\":\"test\"}"))
                .andExpect(status().isServiceUnavailable())
                .andExpect(jsonPath("$.code").value("SERVICE_UNAVAILABLE"))
                .andExpect(jsonPath("$.message").value("Service temporarily unavailable."));
    }

    @Test
    void doesNotTreatUnexpectedConditionalFailureAsOutOfStock() throws Exception {
        when(purchases.purchase("test")).thenThrow(
                ConditionalCheckFailedException.builder().statusCode(400).message("private detail").build());

        mvc.perform(post("/api/orders").contentType(MediaType.APPLICATION_JSON)
                        .content("{\"productId\":\"test\"}"))
                .andExpect(status().isInternalServerError())
                .andExpect(jsonPath("$.code").value("INTERNAL_ERROR"));
    }

    @Test
    void mapsUnresolvedTransactionContentionTo503() throws Exception {
        when(purchases.purchase("test")).thenThrow(
                new TemporaryPurchaseException("private detail", new IllegalStateException()));

        mvc.perform(post("/api/orders").contentType(MediaType.APPLICATION_JSON)
                        .content("{\"productId\":\"test\"}"))
                .andExpect(status().isServiceUnavailable())
                .andExpect(jsonPath("$.code").value("SERVICE_UNAVAILABLE"))
                .andExpect(jsonPath("$.message").value("Service temporarily unavailable."));
    }

    @Test
    void hidesUnexpectedInternalDetails() throws Exception {
        when(purchases.purchase("test")).thenThrow(new IllegalStateException("private detail"));

        mvc.perform(post("/api/orders").contentType(MediaType.APPLICATION_JSON)
                        .content("{\"productId\":\"test\"}"))
                .andExpect(status().isInternalServerError())
                .andExpect(jsonPath("$.code").value("INTERNAL_ERROR"))
                .andExpect(jsonPath("$.message").value("An unexpected error occurred."));
    }
}
