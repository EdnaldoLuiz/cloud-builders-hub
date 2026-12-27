package io.github.ednaldoluiz.paymentapi.payment;

import java.net.URI;
import java.net.http.HttpClient;
import java.time.Duration;
import java.time.Instant;
import org.springframework.beans.factory.annotation.Value;
import org.springframework.http.HttpStatus;
import org.springframework.http.client.JdkClientHttpRequestFactory;
import org.springframework.stereotype.Component;
import org.springframework.web.client.RestClient;
import org.springframework.web.client.RestClientException;
import org.springframework.web.server.ResponseStatusException;

@Component
class ProviderClient {
    private final RestClient client;

    ProviderClient(@Value("${lab.provider.url}") URI url) {
        if (!"http".equals(url.getScheme()) || !"127.0.0.1".equals(url.getHost())) {
            throw new IllegalArgumentException("The local provider must be on 127.0.0.1");
        }
        var factory = new JdkClientHttpRequestFactory(HttpClient.newBuilder()
                .connectTimeout(Duration.ofSeconds(2)).build());
        factory.setReadTimeout(Duration.ofSeconds(2));
        client = RestClient.builder().baseUrl(url.toString()).requestFactory(factory).build();
    }

    ProviderReceipt charge(ExternalIntent intent, PaymentRequest request, boolean protectedProvider, LabFault fault) {
        try {
            var call = client.post().uri("/internal/charges");
            if (protectedProvider) call.header("Idempotency-Key", intent.providerKey());
            if (fault == LabFault.BEFORE_PROVIDER_CHARGE || fault == LabFault.AFTER_PROVIDER_CHARGE) {
                call.header("X-Lab-Fault", fault.headerValue);
            }
            ProviderReceipt result = call.body(new ProviderRequest(intent.intentKey(),
                    request.amountMinor(), request.currency())).retrieve().body(ProviderReceipt.class);
            if (result == null || result.chargeId() == null || result.createdAt() == null
                    || !intent.intentKey().equals(result.operationId())
                    || result.amountMinor() != request.amountMinor()
                    || !request.currency().equals(result.currency())) {
                throw new IllegalStateException("Provider returned an invalid receipt");
            }
            return result;
        } catch (RestClientException failure) {
            // Do not retry automatically here. The caller can explicitly recover the same intent.
            throw new ResponseStatusException(HttpStatus.SERVICE_UNAVAILABLE,
                    "Provider outcome unresolved; payment remains pending", failure);
        }
    }

    record ProviderRequest(String operationId, long amountMinor, String currency) { }
    record ProviderReceipt(String chargeId, String operationId, long amountMinor,
                           String currency, Instant createdAt) { }
}
