package io.github.ednaldoluiz.blackfriday.controller;

import org.junit.jupiter.api.BeforeEach;
import org.junit.jupiter.api.Test;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.boot.test.context.SpringBootTest;
import org.springframework.test.context.ActiveProfiles;
import org.springframework.test.web.servlet.MockMvc;
import org.springframework.test.web.servlet.setup.MockMvcBuilders;
import org.springframework.web.context.WebApplicationContext;

import static org.hamcrest.Matchers.containsString;
import static org.springframework.test.web.servlet.request.MockMvcRequestBuilders.get;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.content;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.jsonPath;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.status;

@SpringBootTest(properties = "lab.purchase-strategy=naive")
@ActiveProfiles("local")
class StorefrontTests {

    @Autowired
    private WebApplicationContext context;

    private MockMvc mvc;

    @BeforeEach
    void setUp() {
        mvc = MockMvcBuilders.webAppContextSetup(context).build();
    }

    @Test
    void servesStorefront() throws Exception {
        mvc.perform(get("/index.html"))
                .andExpect(status().isOk())
                .andExpect(content().string(containsString("/js/app.js")));
    }

    @Test
    void servesLocalAssets() throws Exception {
        for (String path : new String[]{"/css/styles.css", "/js/app.js",
                "/js/api.js", "/js/catalog.js", "/js/views.js", "/js/experiment.js",
                "/images/headphones.webp", "/images/smartwatch.webp",
                "/images/keyboard.webp", "/images/mouse.webp"}) {
            mvc.perform(get(path)).andExpect(status().isOk());
        }
    }

    @Test
    void exposesConfiguredStrategy() throws Exception {
        mvc.perform(get("/api/lab/info"))
                .andExpect(status().isOk())
                .andExpect(jsonPath("$.strategy").value("naive"));
    }
}
