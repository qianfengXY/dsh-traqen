package io.traqen.javaindex;

import com.fasterxml.jackson.databind.JsonNode;
import com.fasterxml.jackson.databind.ObjectMapper;
import java.nio.file.Files;
import java.nio.file.Path;
import java.util.List;
import org.junit.jupiter.api.Test;
import org.junit.jupiter.api.io.TempDir;
import static org.junit.jupiter.api.Assertions.*;

/** Source-only fixtures; no fixture is compiled or run. */
class AsyncBoundaryTest {
    @TempDir Path root;
    private static final List<String> ROOTS = List.of("src/main/java");

    private JsonNode analyze(String source) throws Exception {
        Path file = root.resolve("src/main/java/demo/Controller.java");
        Files.createDirectories(file.getParent());
        Files.writeString(file, source);
        var http = JavaHttpAnalyzer.analyze(root, ROOTS, "https://example.invalid/async.git", "0".repeat(40));
        return new ObjectMapper().valueToTree(CallChainAnalyzer.enrich(root, ROOTS, List.of(), http));
    }

    @Test void onlyCallsToSpringAsyncCarryFlagWithoutChangingCertaintyOrTraversal() throws Exception {
        String source = """
                package demo;
                import org.springframework.web.bind.annotation.RestController;
                import org.springframework.web.bind.annotation.GetMapping;
                import org.springframework.scheduling.annotation.Async;
                @RestController class Controller {
                    @GetMapping("/run") public void run() { sync(); work(); }
                    void sync() {}
                    @Async("executor") void work() { downstream(); }
                    void downstream() {}
                }
                """;
        JsonNode doc = analyze(source);
        int flagged = 0, calls = 0;
        for (JsonNode edge : doc.path("edges")) {
            if (!edge.path("kind").asText().equals("calls")) {
                assertFalse(edge.has("async"));
                continue;
            }
            calls++;
            assertEquals("certain", edge.path("certainty").asText());
            if (edge.path("to").asText().endsWith("#work()")) {
                assertTrue(edge.path("async").asBoolean());
                flagged++;
            } else assertFalse(edge.has("async"));
        }
        assertEquals(3, calls);
        assertEquals(1, flagged);
        JsonNode sync = analyze(source.replace("@Async(\"executor\") ", ""));
        JsonNode stripped = doc.deepCopy();
        for (JsonNode edge : stripped.path("edges")) ((com.fasterxml.jackson.databind.node.ObjectNode) edge).remove("async");
        // Annotation removal changes method source ranges but not graph topology/certainty.
        assertEquals(sync.path("nodes").size(), stripped.path("nodes").size());
        assertEquals(sync.path("edges"), stripped.path("edges"));
    }

    @Test void unrelatedSameSimpleNameAnnotationIsNotAsyncBoundary() throws Exception {
        JsonNode doc = analyze("""
                package demo;
                import org.springframework.web.bind.annotation.RestController;
                import org.springframework.web.bind.annotation.GetMapping;
                @interface Async {}
                @RestController class Controller {
                    @GetMapping("/run") void run() { work(); }
                    @Async void work() {}
                }
                """);
        assertTrue(doc.path("edges").size() > 0);
        for (JsonNode edge : doc.path("edges")) assertFalse(edge.has("async"));
    }
}
