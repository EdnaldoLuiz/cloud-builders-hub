package io.github.ednaldoluiz.blackfriday.controller;

import io.github.ednaldoluiz.blackfriday.config.LabResources;
import java.net.URI;
import org.junit.jupiter.api.Test;
import org.springframework.test.web.servlet.setup.MockMvcBuilders;
import software.amazon.awssdk.auth.credentials.AwsBasicCredentials;
import software.amazon.awssdk.auth.credentials.StaticCredentialsProvider;
import software.amazon.awssdk.core.exception.SdkClientException;
import software.amazon.awssdk.regions.Region;
import software.amazon.awssdk.services.s3.presigner.S3Presigner;
import software.amazon.awssdk.services.s3.presigner.model.GetObjectPresignRequest;
import static org.hamcrest.Matchers.containsString;
import static org.junit.jupiter.api.Assertions.*;
import static org.mockito.ArgumentMatchers.any;
import static org.mockito.Mockito.*;
import static org.springframework.test.web.servlet.request.MockMvcRequestBuilders.get;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.*;

class ProductImageControllerTests {
    private final LabResources resources = new LabResources(
            "drop-lab-products", "drop-lab-orders", "drop-lab-assets-example");

    @Test
    void signsOnlyKnownImagesWithFiveMinuteExpiryWithoutNetwork() throws Exception {
        try (var signer = S3Presigner.builder().region(Region.US_EAST_1)
                .endpointOverride(URI.create("https://s3.us-east-1.amazonaws.com"))
                .credentialsProvider(StaticCredentialsProvider.create(
                        AwsBasicCredentials.create("fake-test-key", "fake-test-secret")))
                .build()) {
            var mvc = MockMvcBuilders.standaloneSetup(new ProductImageController(signer, resources)).build();
            for (String name : new String[]{"headphones.webp", "smartwatch.webp", "keyboard.webp", "mouse.webp"}) {
                var result = mvc.perform(get("/images/" + name))
                        .andExpect(status().isFound())
                        .andExpect(header().string("Cache-Control", containsString("no-store")))
                        .andReturn();
                URI url = URI.create(result.getResponse().getHeader("Location"));
                assertEquals("https", url.getScheme());
                // Both SDK addressing styles resolve to this exact bucket and object.
                if ("drop-lab-assets-example.s3.us-east-1.amazonaws.com".equals(url.getHost())) {
                    assertEquals("/images/" + name, url.getPath());
                } else {
                    assertEquals("s3.us-east-1.amazonaws.com", url.getHost());
                    assertEquals("/drop-lab-assets-example/images/" + name, url.getPath());
                }
                assertTrue(url.getRawQuery().contains("X-Amz-Expires=300"));
                assertTrue(url.getRawQuery().contains("X-Amz-Signature="));
            }
        }
    }

    @Test
    void rejectsUnknownObjectsWithoutSigning() throws Exception {
        var signer = mock(S3Presigner.class);
        var mvc = MockMvcBuilders.standaloneSetup(new ProductImageController(signer, resources)).build();
        mvc.perform(get("/images/private.webp")).andExpect(status().isNotFound());
        mvc.perform(get("/images/application.jar")).andExpect(status().isNotFound());
        verifyNoInteractions(signer);
    }

    @Test
    void signingFailureReturnsUnavailableWithoutDetails() throws Exception {
        var signer = mock(S3Presigner.class);
        when(signer.presignGetObject(any(GetObjectPresignRequest.class)))
                .thenThrow(SdkClientException.create("private credential diagnostic"));
        var mvc = MockMvcBuilders.standaloneSetup(new ProductImageController(signer, resources)).build();
        mvc.perform(get("/images/headphones.webp")).andExpect(status().isServiceUnavailable())
                .andExpect(content().string(""))
                .andExpect(header().doesNotExist("Location"));
    }
}
