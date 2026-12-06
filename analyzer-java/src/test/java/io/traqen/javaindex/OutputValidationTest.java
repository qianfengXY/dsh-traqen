package io.traqen.javaindex;

import com.fasterxml.jackson.databind.*;
import com.networknt.schema.*;
import java.nio.file.*;
import java.util.*;
import org.junit.jupiter.api.Test;
import static org.junit.jupiter.api.Assertions.*;

class OutputValidationTest {
    @Test void explicitlySelectedArtifactConformsToSchemaAndGraph() throws Exception {
        String file = System.getProperty("traqen.validate");
        if (file == null) return; // Optional independent validation, never runs corpus code.
        ObjectMapper json = new ObjectMapper();
        var schema = JsonSchemaFactory.getInstance(SpecVersion.VersionFlag.V202012)
                .getSchema(json.readTree(Files.readAllBytes(Path.of("../contract/traqen-index.schema.json"))));
        JsonNode d = json.readTree(Files.readAllBytes(Path.of(file)));
        assertEquals(Set.of(), schema.validate(d));
        validateGraph(d);
    }

    @Test void registersReferencesRequireSymbolsAndExistingValidRules() {
        ObjectMapper json = new ObjectMapper();
        var document = json.valueToTree(IndexDocument.document("https://example.invalid/callback.git", "0".repeat(40),
                List.of("src/main/java"), List.of(
                        IndexDocument.object("id", "java:demo.C#register()", "kind", "symbol"),
                        IndexDocument.object("id", "java:demo.C.Callback#run()", "kind", "symbol"),
                        IndexDocument.object("id", "rule:callback", "kind", "rule", "valid", true)),
                List.of(IndexDocument.object("from", "java:demo.C#register()", "to", "java:demo.C.Callback#run()",
                        "kind", "registers", "trigger", "transaction_after_commit", "rule", "rule:callback")), List.of()));
        // This focused graph check is separate from structural Schema validation.
        var nodes = (com.fasterxml.jackson.databind.node.ArrayNode) document.path("nodes");
        var sorted = new ArrayList<JsonNode>();
        nodes.forEach(sorted::add);
        sorted.sort(Comparator.comparing(node -> node.path("id").asText()));
        nodes.removeAll();
        sorted.forEach(nodes::add);
        validateGraph(document);
        for (String defect : List.of("missing-rule", "invalid-rule", "wrong-rule-kind", "wrong-from-kind", "wrong-to-kind")) {
            JsonNode invalid = document.deepCopy();
            for (JsonNode node : invalid.path("nodes")) {
                var object = (com.fasterxml.jackson.databind.node.ObjectNode) node;
                if (node.path("id").asText().equals("rule:callback")) {
                    switch (defect) {
                        case "missing-rule" -> object.put("id", "rule:other");
                        case "invalid-rule" -> object.put("valid", false);
                        case "wrong-rule-kind" -> object.put("kind", "symbol");
                        default -> { }
                    }
                }
                if (defect.equals("wrong-from-kind") && node.path("id").asText().equals("java:demo.C#register()"))
                    object.put("kind", "test");
                if (defect.equals("wrong-to-kind") && node.path("id").asText().equals("java:demo.C.Callback#run()"))
                    object.put("kind", "test");
            }
            assertThrows(AssertionError.class, () -> validateGraph(invalid), defect);
        }
    }

    private static void validateGraph(JsonNode document) {
        TreeSet<String> ids = new TreeSet<>();
        Map<String, JsonNode> nodes = new HashMap<>();
        List<String> order = new ArrayList<>();
        for (JsonNode node : document.path("nodes")) {
            String id = node.path("id").asText();
            assertTrue(ids.add(id));
            nodes.put(id, node);
            order.add(id);
        }
        assertEquals(new ArrayList<>(ids), order);
        List<String> edges = new ArrayList<>();
        for (JsonNode edge : document.path("edges")) {
            String from = edge.path("from").asText(), to = edge.path("to").asText();
            assertTrue(ids.contains(from));
            assertTrue(ids.contains(to));
            if (edge.path("kind").asText().equals("registers")) {
                assertEquals("symbol", nodes.get(from).path("kind").asText());
                assertEquals("symbol", nodes.get(to).path("kind").asText());
                if (edge.has("rule")) {
                    JsonNode rule = nodes.get(edge.path("rule").asText());
                    assertNotNull(rule, "registers rule reference must exist");
                    assertEquals("rule", rule.path("kind").asText());
                    assertTrue(rule.path("valid").isBoolean() && rule.path("valid").booleanValue(),
                            "registers rule must have source-validated basis");
                }
            }
            // exercises edges with the same endpoints but distinct mocked modes are separate facts.
            edges.add(from+"\0"+to+"\0"+edge.path("kind").asText()
                    + (edge.has("mocked") ? "\0" + edge.path("mocked").asText() : ""));
        }
        assertEquals(new ArrayList<>(new TreeSet<>(edges)), edges);
    }
}
