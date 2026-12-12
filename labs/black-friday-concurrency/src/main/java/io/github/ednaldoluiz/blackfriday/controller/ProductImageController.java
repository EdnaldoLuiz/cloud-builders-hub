package io.github.ednaldoluiz.blackfriday.controller;

import io.github.ednaldoluiz.blackfriday.config.LabResources;
import java.net.URI;
import java.time.Duration;
import java.util.Set;
import org.springframework.context.annotation.Profile;
import org.springframework.http.CacheControl;
import org.springframework.http.HttpStatus;
import org.springframework.http.ResponseEntity;
import org.springframework.web.bind.annotation.GetMapping;
import org.springframework.web.bind.annotation.PathVariable;
import org.springframework.web.bind.annotation.RestController;
import software.amazon.awssdk.core.exception.SdkException;
import software.amazon.awssdk.services.s3.model.GetObjectRequest;
import software.amazon.awssdk.services.s3.presigner.S3Presigner;
import software.amazon.awssdk.services.s3.presigner.model.GetObjectPresignRequest;

/** Managed-only redirect for the four bundled, synthetic catalog images. */
@RestController
@Profile("aws & !local")
public class ProductImageController {

    private static final Set<String> IMAGES = Set.of(
            "headphones.webp", "smartwatch.webp", "keyboard.webp", "mouse.webp");
    private final S3Presigner presigner;
    private final LabResources resources;

    public ProductImageController(S3Presigner presigner, LabResources resources) {
        this.presigner = presigner;
        this.resources = resources;
    }

    @GetMapping("/images/{filename}")
    public ResponseEntity<Void> image(@PathVariable("filename") String filename) {
        if (!IMAGES.contains(filename)) {
            return ResponseEntity.notFound().build();
        }
        try {
            var request = GetObjectPresignRequest.builder()
                    .signatureDuration(Duration.ofMinutes(5))
                    .getObjectRequest(GetObjectRequest.builder()
                            .bucket(resources.assetsBucket()).key("images/" + filename).build())
                    .build();
            var signed = presigner.presignGetObject(request);
            return ResponseEntity.status(HttpStatus.FOUND)
                    .cacheControl(CacheControl.noStore())
                    .location(URI.create(signed.url().toExternalForm())).build();
        } catch (SdkException exception) {
            // Do not reveal credentials, signing URLs or internal SDK details.
            return ResponseEntity.status(HttpStatus.SERVICE_UNAVAILABLE)
                    .cacheControl(CacheControl.noStore()).build();
        }
    }
}
