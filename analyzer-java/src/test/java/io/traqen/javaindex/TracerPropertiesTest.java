package io.traqen.javaindex;

import com.fasterxml.jackson.databind.JsonNode;
import com.fasterxml.jackson.databind.ObjectMapper;
import java.nio.file.Files;
import java.nio.file.Path;
import java.util.List;
import java.util.Set;
import java.util.TreeSet;
import org.junit.jupiter.api.Test;
import static org.junit.jupiter.api.Assertions.*;

/** Synthetic source text only: no corpus class is compiled, loaded or executed. */
class TracerPropertiesTest {
    private JsonNode analyze(String fields) throws Exception {
        Path root = Files.createTempDirectory("tracer-properties-").toAbsolutePath();
        Path source = root.resolve("src/main/java/demo");
        Files.createDirectories(source);
        Files.writeString(source.resolve("TracerProperties.java"), """
                package demo;
                import lombok.Data;
                import org.springframework.boot.context.properties.ConfigurationProperties;
                @ConfigurationProperties("yudao.tracer")
                @Data
                public class TracerProperties {
                """ + fields + "\n}\n");
        Files.writeString(source.resolve("Controller.java"), """
                package demo;
                import org.springframework.web.bind.annotation.RestController;
                import org.springframework.web.bind.annotation.GetMapping;
                @RestController class Controller {
                    TracerProperties properties;
                    @GetMapping("/tracer") void trace() {}
                }
                """);
        List<String> roots = List.of("src/main/java");
        var http = JavaHttpAnalyzer.analyze(root, roots, "https://example.invalid/tracer.git", "0".repeat(40));
        var result = CallChainAnalyzer.analyze(root, roots, List.of(), http, FrameworkRules.none(), List.of(), List.of()).document();
        return new ObjectMapper().valueToTree(result);
    }

    private Set<String> keys(JsonNode document) {
        Set<String> result = new TreeSet<>();
        document.path("nodes").forEach(node -> {
            if (node.path("kind").asText().equals("config")) result.add(node.path("key").asText());
        });
        return result;
    }

    @Test void emptyTracerPropertiesIsAPrefixNotAConfigurationKey() throws Exception {
        JsonNode document = analyze("");
        assertEquals(Set.of(), keys(document));
        document.path("edges").forEach(edge -> assertNotEquals("reads_config", edge.path("kind").asText()));
        document.path("diagnostics").forEach(diagnostic -> assertFalse(diagnostic.path("code").asText().startsWith("CONFIG_")));
    }

    @Test void aBindableFieldWouldCreateAConcreteKeyButNeverTheBarePrefix() throws Exception {
        assertEquals(Set.of("yudao.tracer.enabled"), keys(analyze("private boolean enabled;")));
    }
}
