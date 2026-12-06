package io.traqen.javaindex;

import com.fasterxml.jackson.databind.ObjectMapper;
import com.fasterxml.jackson.databind.node.ObjectNode;
import com.networknt.schema.JsonSchema;
import com.networknt.schema.JsonSchemaFactory;
import com.networknt.schema.SpecVersion;
import java.nio.file.Files;
import java.nio.file.Path;
import java.util.List;
import java.util.Set;
import org.junit.jupiter.api.BeforeEach;
import org.junit.jupiter.api.Test;
import static org.junit.jupiter.api.Assertions.*;

class SchemaV03Test {
    private static final String CANDIDATE =
            "com.baomidou.mybatisplus.core.mapper.BaseMapper#updateById(T)";
    private final ObjectMapper json = new ObjectMapper();
    private JsonSchema schema;

    @BeforeEach void loadSchema() throws Exception {
        schema = JsonSchemaFactory.getInstance(SpecVersion.VersionFlag.V202012)
                .getSchema(json.readTree(Files.readAllBytes(Path.of("../contract/traqen-index.schema.json"))));
    }

    @Test void acceptsAccessesWithAndWithoutPairedResolutionMetadata() throws Exception {
        ObjectNode document = document();
        ObjectNode edge = edge("accesses");
        document.withArray("edges").add(edge);
        assertValid(document);
        addResolutionMetadata(edge);
        assertValid(document);
        edge.withArray("candidates")
                .insert(0, "com.baomidou.mybatisplus.core.mapper.BaseMapper#update(T,com.baomidou.mybatisplus.core.conditions.Wrapper<T>)");
        assertValid(document);
    }

    @Test void requiresResolutionAndCandidatesTogether() throws Exception {
        for (String missing : List.of("resolution", "candidates")) {
            ObjectNode document = document();
            ObjectNode edge = edge("accesses");
            addResolutionMetadata(edge);
            document.withArray("edges").add(edge);
            assertValid(document);
            edge.remove(missing);
            assertInvalid(document, "missing " + missing);
        }
    }

    @Test void rejectsEmptyDuplicateOrInvalidCandidates() throws Exception {
        for (String candidates : List.of("[]", "[\"\"]", "[null]", "[1]", "null", "\"candidate\"",
                "[\"" + CANDIDATE + "\",\"" + CANDIDATE + "\"]")) {
            ObjectNode document = document();
            ObjectNode edge = edge("accesses");
            addResolutionMetadata(edge);
            document.withArray("edges").add(edge);
            assertValid(document);
            edge.set("candidates", json.readTree(candidates));
            assertInvalid(document, "invalid candidates " + candidates);
        }
    }

    @Test void rejectsWrongResolution() throws Exception {
        for (String resolution : List.of("\"\"", "\"overload\"", "\"OVERLOAD_INDEPENDENT\"", "null", "1")) {
            ObjectNode document = document();
            ObjectNode edge = edge("accesses");
            addResolutionMetadata(edge);
            document.withArray("edges").add(edge);
            assertValid(document);
            edge.set("resolution", json.readTree(resolution));
            assertInvalid(document, "invalid resolution " + resolution);
        }
    }

    @Test void rejectsResolutionMetadataOnEveryNonAccessEdgeKind() throws Exception {
        for (String kind : List.of("handled_by", "path_rule", "job_rule", "calls", "registers", "implemented_by", "exercises")) {
            for (String fields : List.of("resolution", "candidates", "both")) {
                ObjectNode document = document();
                ObjectNode edge = edge(kind);
                document.withArray("edges").add(edge);
                assertValid(document);
                addSelectedMetadata(edge, fields);
                assertInvalid(document, kind + " with " + fields);
            }
        }
    }

    @Test void rejectsResolutionMetadataOnDiagnostics() throws Exception {
        for (String code : List.of("EXAMPLE_DIAGNOSTIC", "CALL_UNRESOLVED")) {
            for (String fields : List.of("resolution", "candidates", "both")) {
                ObjectNode document = document();
                ObjectNode diagnostic = json.createObjectNode().put("code", code).put("message", "Unresolved call.");
                diagnostic.set("evidence", evidence());
                if (code.equals("CALL_UNRESOLVED")) {
                    diagnostic.put("expression", "mapper.update(value, wrapper)").put("reason", "symbol_resolution");
                }
                document.withArray("diagnostics").add(diagnostic);
                assertValid(document);
                addSelectedMetadata(diagnostic, fields);
                assertInvalid(document, code + " with " + fields);
            }
        }
    }

    @Test void rejectsResolutionMetadataOnEveryNodeKind() throws Exception {
        for (String kind : List.of("entrypoint", "symbol", "rule", "table")) {
            for (String fields : List.of("resolution", "candidates", "both")) {
                ObjectNode document = document();
                ObjectNode node = node(kind);
                document.withArray("nodes").add(node);
                assertValid(document);
                addSelectedMetadata(node, fields);
                assertInvalid(document, kind + " with " + fields);
            }
        }
    }

    @Test void acceptsCertainRegistersWithOptionalPairedRuleAndAggregatedEvidence() throws Exception {
        ObjectNode document = document();
        ObjectNode edge = edge("registers");
        document.withArray("edges").add(edge);
        assertValid(document);
        edge.put("trigger", "transaction_after_commit").put("rule", "rule:callback-example");
        document.withArray("nodes").add(node("rule").put("id", "rule:callback-example"));
        assertValid(document);
        edge.putArray("evidences").add(evidence()).add(evidence().put("startLine", 2).put("endLine", 2));
        assertValid(document);
    }

    @Test void registersRequiresAllBaseFieldsAndCertainDerivedSymbolEndpoints() throws Exception {
        for (String field : List.of("from", "to", "kind", "origin", "certainty", "evidence")) {
            ObjectNode document = document();
            ObjectNode edge = edge("registers");
            document.withArray("edges").add(edge);
            assertValid(document);
            edge.remove(field);
            assertInvalid(document, "registers missing " + field);
        }
        for (String certainty : List.of("ambiguous", "unresolved", "", "CERTAIN")) {
            ObjectNode document = document();
            document.withArray("edges").add(edge("registers").put("certainty", certainty));
            assertInvalid(document, "registers certainty " + certainty);
        }
        for (String origin : List.of("declared_rule", "", "declared")) {
            ObjectNode document = document();
            document.withArray("edges").add(edge("registers").put("origin", origin));
            assertInvalid(document, "registers origin " + origin);
        }
        for (String field : List.of("from", "to")) {
            for (String id : List.of("http:GET /example", "job:example", "test:example.Test#run",
                    "rule:example", "table:example", "java:bad")) {
                ObjectNode document = document();
                document.withArray("edges").add(edge("registers").put(field, id));
                assertInvalid(document, "registers " + field + " " + id);
            }
        }
    }

    @Test void registersRequiresTriggerAndRuleTogetherWithStrictValues() throws Exception {
        for (String field : List.of("trigger", "rule")) {
            ObjectNode document = document();
            ObjectNode edge = edge("registers").put("trigger", "transaction_after_commit").put("rule", "rule:example");
            document.withArray("edges").add(edge);
            assertValid(document);
            edge.remove(field);
            assertInvalid(document, "registers missing paired " + field);
        }
        for (String trigger : List.of("\"\"", "\" \"", "\"after-commit\"", "\"After_commit\"",
                "\"1after_commit\"", "\"after commit\"", "\"after_commit\\n\"", "null", "1", "[]")) {
            ObjectNode document = document();
            ObjectNode edge = edge("registers").put("rule", "rule:example");
            edge.set("trigger", json.readTree(trigger));
            document.withArray("edges").add(edge);
            assertInvalid(document, "registers trigger " + trigger);
        }
        for (String rule : List.of("\"\"", "\"rule:\"", "\"example\"", "\"rule:bad name\"",
                "\"rule:bad\\n\"", "null", "1", "[]")) {
            ObjectNode document = document();
            ObjectNode edge = edge("registers").put("trigger", "transaction_after_commit");
            edge.set("rule", json.readTree(rule));
            document.withArray("edges").add(edge);
            assertInvalid(document, "registers rule " + rule);
        }
    }

    @Test void registersRejectsUnrelatedFieldsAndMalformedEvidenceAggregation() throws Exception {
        for (String field : List.of("id", "async", "mocked", "operation", "operations", "resolution", "candidates", "extra")) {
            ObjectNode document = document();
            document.withArray("edges").add(edge("registers").put(field, true));
            assertInvalid(document, "registers unrelated " + field);
        }
        for (String evidences : List.of("null", "[]", "[{}]", "[1,2]")) {
            ObjectNode document = document();
            ObjectNode edge = edge("registers");
            edge.set("evidences", json.readTree(evidences));
            document.withArray("edges").add(edge);
            assertInvalid(document, "registers evidences " + evidences);
        }
        ObjectNode document = document();
        ObjectNode edge = edge("registers");
        document.withArray("edges").add(edge);
        edge.putArray("evidences").add(evidence());
        assertInvalid(document, "registers single aggregate evidence");
        edge.withArray("evidences").add(evidence());
        assertInvalid(document, "registers duplicate aggregate evidence");
    }

    @Test void triggerAndRuleMetadataIsRestrictedToRegisters() throws Exception {
        for (String kind : List.of("handled_by", "path_rule", "job_rule", "calls", "implemented_by", "accesses", "exercises")) {
            for (String field : List.of("trigger", "rule", "both")) {
                ObjectNode document = document();
                ObjectNode edge = edge(kind);
                document.withArray("edges").add(edge);
                assertValid(document);
                if (!field.equals("rule")) edge.put("trigger", "transaction_after_commit");
                if (!field.equals("trigger")) edge.put("rule", "rule:example");
                assertInvalid(document, kind + " callback metadata " + field);
            }
        }
    }

    @Test void emitsContract0101Versions() {
        var document = IndexDocument.document("https://example.invalid/schema-test.git", "0".repeat(40),
                List.of("src/main/java"), List.of(), List.of(), List.of());
        ObjectNode emitted = json.valueToTree(document);
        assertEquals("0.11.0", emitted.path("schemaVersion").asText());
        assertEquals("0.11.1", emitted.path("analyzer").path("version").asText());
        assertValid(emitted);
    }

    @Test void rejectsOldSchemaAndAnalyzerVersionsIndividuallyAndTogether() throws Exception {
        for (String version : List.of("0.2", "0.3", "0.4", "0.5", "0.6", "0.7", "0.8", "0.9", "0.10")) {
            ObjectNode document = document();
            assertValid(document);
            document.put("schemaVersion", version);
            assertInvalid(document, "schemaVersion " + version + " alone");

            document = document();
            ((ObjectNode) document.path("analyzer")).put("version", version + ".0");
            assertInvalid(document, "analyzer version " + version + ".0 alone");
            document.put("schemaVersion", version);
            assertInvalid(document, "legacy " + version + " / " + version + ".0 document");
        }
    }

    private ObjectNode document() throws Exception {
        return (ObjectNode) json.readTree("""
                {
                  "schemaVersion": "0.11.0",
                  "source": {
                    "repo": "https://example.invalid/schema-test.git",
                    "commit": "0000000000000000000000000000000000000000",
                    "scanRoots": ["src/main/java"]
                  },
                  "analyzer": {"name": "traqen-analyzer-java", "version": "0.11.0"},
                  "nodes": [],
                  "edges": [],
                  "diagnostics": []
                }
                """);
    }

    private ObjectNode edge(String kind) {
        ObjectNode edge = json.createObjectNode()
                .put("from", switch (kind) {
                    case "handled_by", "path_rule" -> "http:GET /example";
                    case "job_rule" -> "job:example";
                    case "exercises" -> "test:example.ServiceTest#run";
                    default -> "java:example.Controller#run()";
                })
                .put("to", switch (kind) {
                    case "path_rule", "job_rule" -> "rule:example";
                    case "accesses" -> "table:example";
                    default -> "java:example.Service#run()";
                })
                .put("kind", kind)
                .put("origin", kind.endsWith("_rule") ? "declared_rule" : "derived")
                .put("certainty", "certain");
        edge.set("evidence", evidence());
        if (kind.equals("accesses")) edge.put("operation", "write");
        if (kind.equals("exercises")) edge.put("mocked", false);
        return edge;
    }

    private ObjectNode node(String kind) {
        ObjectNode node = json.createObjectNode().put("kind", kind);
        switch (kind) {
            case "entrypoint" -> {
                node.put("id", "http:GET /example").put("protocol", "http").put("httpMethod", "GET")
                        .put("path", "/example").put("pathResolved", true).put("declaredPath", "/example")
                        .put("pathOrigin", "declared").put("certainty", "certain");
                node.set("declaredIn", evidence());
                node.putArray("declarations").add(evidence());
            }
            case "symbol" -> {
                node.put("id", "java:example.Controller#run()").put("symbolKind", "method")
                        .put("className", "example.Controller").put("methodName", "run");
                node.putArray("paramTypes");
                node.set("evidence", evidence());
            }
            case "rule" -> {
                node.put("id", "rule:example").put("description", "Example rule.").put("valid", true);
                node.set("evidence", evidence());
                node.putArray("basis").add(evidence().put("snippet", "class Example {}"));
            }
            case "table" -> {
                node.put("id", "table:example").put("name", "example");
                node.set("evidence", evidence());
            }
            default -> throw new IllegalArgumentException(kind);
        }
        return node;
    }

    private ObjectNode evidence() {
        return json.createObjectNode().put("file", "src/main/java/example/Example.java")
                .put("startLine", 1).put("endLine", 1);
    }

    private void addResolutionMetadata(ObjectNode target) {
        target.put("resolution", "overload_independent");
        target.putArray("candidates").add(CANDIDATE);
    }

    private void addSelectedMetadata(ObjectNode target, String fields) {
        if (!fields.equals("candidates")) target.put("resolution", "overload_independent");
        if (!fields.equals("resolution")) target.putArray("candidates").add(CANDIDATE);
    }

    private void assertValid(ObjectNode document) {
        assertEquals(Set.of(), schema.validate(document), document::toPrettyString);
    }

    private void assertInvalid(ObjectNode document, String description) {
        assertFalse(schema.validate(document).isEmpty(), description);
    }
}
