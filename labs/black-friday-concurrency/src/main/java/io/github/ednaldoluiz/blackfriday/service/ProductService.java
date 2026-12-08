package io.github.ednaldoluiz.blackfriday.service;

import io.github.ednaldoluiz.blackfriday.exception.ProductNotFoundException;
import io.github.ednaldoluiz.blackfriday.model.Product;
import io.github.ednaldoluiz.blackfriday.repository.ProductRepository;
import java.util.List;
import org.springframework.stereotype.Service;

@Service
public class ProductService {

    private final ProductRepository productRepository;

    public ProductService(ProductRepository productRepository) {
        this.productRepository = productRepository;
    }

    public List<Product> findAll() {
        return productRepository.findAll();
    }

    public Product findById(String productId) {
        return productRepository.findById(productId)
                .orElseThrow(() -> new ProductNotFoundException(productId));
    }
}
