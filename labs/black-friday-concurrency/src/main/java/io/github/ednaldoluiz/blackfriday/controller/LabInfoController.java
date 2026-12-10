package io.github.ednaldoluiz.blackfriday.controller;

import org.springframework.beans.factory.annotation.Value;
import org.springframework.web.bind.annotation.GetMapping;
import org.springframework.web.bind.annotation.RestController;

@RestController
public class LabInfoController {

    private final String strategy;

    public LabInfoController(@Value("${lab.purchase-strategy}") String strategy) {
        this.strategy = strategy;
    }

    @GetMapping("/api/lab/info")
    public LabInfo info() {
        return new LabInfo(strategy);
    }

    public record LabInfo(String strategy) {}
}
