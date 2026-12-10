package io.github.ednaldoluiz.blackfriday.exception;

import io.github.ednaldoluiz.blackfriday.controller.OrderController;
import io.github.ednaldoluiz.blackfriday.controller.ProductController;
import io.github.ednaldoluiz.blackfriday.dto.ApiError;
import java.io.IOException;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;
import org.springframework.http.HttpHeaders;
import org.springframework.http.HttpStatus;
import org.springframework.http.HttpStatusCode;
import org.springframework.http.ResponseEntity;
import org.springframework.web.bind.annotation.ExceptionHandler;
import org.springframework.web.bind.annotation.RestControllerAdvice;
import org.springframework.web.context.request.WebRequest;
import org.springframework.web.servlet.mvc.method.annotation.ResponseEntityExceptionHandler;
import software.amazon.awssdk.core.exception.ApiCallAttemptTimeoutException;
import software.amazon.awssdk.core.exception.ApiCallTimeoutException;
import software.amazon.awssdk.core.exception.SdkClientException;
import software.amazon.awssdk.core.exception.SdkServiceException;

@RestControllerAdvice(assignableTypes = {ProductController.class, OrderController.class})
public class GlobalExceptionHandler extends ResponseEntityExceptionHandler {

    private static final Logger LOG = LoggerFactory.getLogger(GlobalExceptionHandler.class);

    @ExceptionHandler(ProductNotFoundException.class)
    public ResponseEntity<ApiError> handleProductNotFound(ProductNotFoundException exception) {
        return error(HttpStatus.NOT_FOUND, "PRODUCT_NOT_FOUND", "Product not found.");
    }

    @ExceptionHandler(OutOfStockException.class)
    public ResponseEntity<ApiError> handleOutOfStock(OutOfStockException exception) {
        return error(HttpStatus.CONFLICT, "OUT_OF_STOCK", "Product is out of stock.");
    }

    @ExceptionHandler(TemporaryPurchaseException.class)
    public ResponseEntity<ApiError> handleTemporaryPurchase(TemporaryPurchaseException exception) {
        return unavailable(exception);
    }

    @ExceptionHandler(SdkServiceException.class)
    public ResponseEntity<ApiError> handleServiceFailure(SdkServiceException exception) {
        if (exception.isThrottlingException() || exception.statusCode() == 429
                || exception.statusCode() >= 500) {
            return unavailable(exception);
        }
        return unexpected(exception);
    }

    @ExceptionHandler(SdkClientException.class)
    public ResponseEntity<ApiError> handleClientFailure(SdkClientException exception) {
        if (exception instanceof ApiCallTimeoutException
                || exception instanceof ApiCallAttemptTimeoutException
                || exception.getCause() instanceof IOException) {
            return unavailable(exception);
        }
        return unexpected(exception);
    }

    @ExceptionHandler(Exception.class)
    public ResponseEntity<ApiError> handleUnexpected(Exception exception) {
        return unexpected(exception);
    }

    @Override
    protected ResponseEntity<Object> handleExceptionInternal(
            Exception exception, Object body, HttpHeaders headers,
            HttpStatusCode status, WebRequest request) {
        ApiError apiError;
        if (status.value() == 400) {
            apiError = new ApiError("INVALID_REQUEST",
                    "Invalid request. Provide a non-blank productId for purchases.");
        } else if (status.is5xxServerError()) {
            LOG.error("Unexpected MVC error", exception);
            apiError = new ApiError("INTERNAL_ERROR", "An unexpected error occurred.");
        } else {
            apiError = new ApiError("HTTP_" + status.value(), "Request could not be processed.");
        }
        return super.handleExceptionInternal(exception, apiError, headers, status, request);
    }

    private ResponseEntity<ApiError> unavailable(Exception exception) {
        LOG.warn("DynamoDB temporarily unavailable", exception);
        return error(HttpStatus.SERVICE_UNAVAILABLE, "SERVICE_UNAVAILABLE",
                "Service temporarily unavailable.");
    }

    private ResponseEntity<ApiError> unexpected(Exception exception) {
        LOG.error("Unexpected API error", exception);
        return error(HttpStatus.INTERNAL_SERVER_ERROR, "INTERNAL_ERROR",
                "An unexpected error occurred.");
    }

    private ResponseEntity<ApiError> error(HttpStatus status, String code, String message) {
        return ResponseEntity.status(status).body(new ApiError(code, message));
    }
}
