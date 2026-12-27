package io.github.ednaldoluiz.paymentapi.payment;

import org.springframework.boot.autoconfigure.condition.ConditionalOnProperty;
import org.springframework.context.annotation.Bean;
import org.springframework.context.annotation.Configuration;

@Configuration(proxyBeanMethods = false)
class ExternalPaymentConfiguration {
    @Bean
    @ConditionalOnProperty(name = "lab.payment.strategy", havingValue = "external-unprotected")
    PaymentStrategy unprotectedExternalPayment(ExternalIntentRepository intents,
                                               PaymentChargeRepository charges, ProviderClient provider) {
        return new ExternalPaymentStrategy(intents, charges, provider, false);
    }

    @Bean
    @ConditionalOnProperty(name = "lab.payment.strategy", havingValue = "external-protected")
    PaymentStrategy protectedExternalPayment(ExternalIntentRepository intents,
                                             PaymentChargeRepository charges, ProviderClient provider) {
        return new ExternalPaymentStrategy(intents, charges, provider, true);
    }
}
