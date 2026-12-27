package io.github.ednaldoluiz.paymentapi.payment;

import org.springframework.context.annotation.Bean;
import org.springframework.context.annotation.Configuration;

@Configuration(proxyBeanMethods = false)
class PaymentExperimentHooks {

    @Bean
    MissingIntentHook missingIntentHook() {
        return key -> { };
    }
}
