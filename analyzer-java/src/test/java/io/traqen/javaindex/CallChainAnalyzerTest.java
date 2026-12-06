package io.traqen.javaindex;

import com.fasterxml.jackson.databind.JsonNode;
import com.fasterxml.jackson.databind.ObjectMapper;
import com.networknt.schema.JsonSchemaFactory;
import com.networknt.schema.SpecVersion;
import java.io.IOException;
import java.nio.charset.StandardCharsets;
import java.nio.file.Files;
import java.nio.file.Path;
import java.util.ArrayList;
import java.util.HashSet;
import java.util.List;
import java.util.Map;
import java.util.Set;
import org.junit.jupiter.api.Test;
import org.junit.jupiter.params.ParameterizedTest;
import org.junit.jupiter.params.provider.ValueSource;
import static org.junit.jupiter.api.Assertions.*;

/**
 * Complete, independently hand-authored call-chain goldens. Fixture Java is input data:
 * it is never compiled, executed, or supplied as runtime dependencies. The expected
 * documents are static; no recording/update-golden switch exists in this test.
 */
class CallChainAnalyzerTest {
    private static final ObjectMapper JSON = new ObjectMapper();
    private static final Path FIXTURES = Path.of("src/test/resources/call-fixtures");
    private static final List<String> ROOTS = List.of("src/main/java");
    private static final String REPO = "https://example.invalid/fixture.git";
    private static final String COMMIT = "0".repeat(40);

    private static Map<String, Object> http(Path root) throws IOException {
        // No framework rules and no jar/class directory: Spring annotations are lexical.
        return JavaHttpAnalyzer.analyze(root, ROOTS, REPO, COMMIT);
    }

    private static Map<String, Object> enriched(String name) throws IOException {
        Path root = FIXTURES.resolve(name);
        return CallChainAnalyzer.enrich(root, ROOTS, List.of(), http(root));
    }

    @ParameterizedTest(name = "independent complete golden/schema/determinism: {0}")
    @ValueSource(strings = {"collision", "default-dispatch", "dispatch", "lombok", "lombok-chain", "lombok-config", "lombok-log", "lombok-propagation", "mappers", "signatures"})
    void completeIndependentGoldenSchemaAndTwoRunDeterminism(String name) throws Exception {
        Path root = FIXTURES.resolve(name);
        byte[] expectedBytes = HistoricalGolden.currentBytes(root.resolve("expected.json"));
        Map<String, Object> first = enriched(name);
        Map<String, Object> second = enriched(name);
        byte[] actualBytes = IndexDocument.bytes(first);
        JsonNode expected = JSON.readTree(expectedBytes);
        JsonNode actual = JSON.valueToTree(first);
        assertEquals(expected, JSON.valueToTree(HistoricalGolden.legacy(first)), name + ": legacy semantic document");
        assertArrayEquals(expectedBytes, HistoricalGolden.legacyBytes(actualBytes), name + ": legacy bytes, including key order and LF");
        assertArrayEquals(actualBytes, IndexDocument.bytes(second), name + ": two independent runs");
        var schema = JsonSchemaFactory.getInstance(SpecVersion.VersionFlag.V202012)
                .getSchema(JSON.readTree(Files.readAllBytes(Path.of("../contract/traqen-index.schema.json"))));
        assertEquals(Set.of(), schema.validate(expected), name + ": golden schema");
        assertEquals(Set.of(), schema.validate(actual), name + ": output schema");
        String text = new String(actualBytes, StandardCharsets.UTF_8);
        assertTrue(text.endsWith("\n"));
        assertFalse(text.endsWith("\n\n"));
        assertFalse(text.contains("\r"));
        assertFalse(text.contains(Path.of("").toAbsolutePath().toString()), "No host-specific paths");
        assertArrayEquals(actualBytes, text.getBytes(StandardCharsets.UTF_8));
        checkGraphAndEvidence(actual, root);
    }

    @Test
    void sourceRootNormalizationAndEnrichmentDoNotMutateHttpInput() throws Exception {
        Path root = FIXTURES.resolve("dispatch");
        Map<String, Object> input = http(root);
        byte[] before = IndexDocument.bytes(input);
        Map<String, Object> normalized = CallChainAnalyzer.enrich(root,
                List.of("src/main/java/.", "src/main/java", "src/main/java"), List.of(), input);
        assertArrayEquals(before, IndexDocument.bytes(input), "enrich must not mutate HTTP input");
        assertArrayEquals(HistoricalGolden.currentBytes(root.resolve("expected.json")), HistoricalGolden.legacyBytes(normalized));
    }

    @Test
    void dispatchIncludesAllAndOnlyStaticallyJustifiedProjectTargets() throws Exception {
        JsonNode doc = JSON.valueToTree(enriched("dispatch"));
        assertEquals(Set.of("java:demo.Controller#overloaded(int)",
                "java:demo.Controller#overloaded(java.lang.String)"), idsContaining(doc, "#overloaded("));
        assertTrue(ids(doc).contains("java:demo.Parent#inherited()"));
        assertFalse(ids(doc).contains("java:demo.Child#inherited()"), "Use the declaring parent, not receiver class");
        assertFalse(ids(doc).stream().anyMatch(id -> id.contains("java.lang.System")), "External method is not a node");
        List<JsonNode> implementations = edgesOfKind(doc, "implemented_by");
        assertEquals(3, implementations.size());
        assertEquals(1, implementations.stream().filter(e -> e.path("certainty").asText().equals("certain")).count());
        assertEquals(2, implementations.stream().filter(e -> e.path("certainty").asText().equals("ambiguous")).count());
        assertEquals(List.of("INTERFACE_IMPLEMENTATION_MISSING"), diagnosticCodes(doc));
    }

    @Test
    void accessorSuppressionRequiresAnExistingFieldAndCorrectArguments() throws Exception {
        JsonNode doc = JSON.valueToTree(enriched("lombok"));
        assertEquals(2, doc.path("nodes").size(), "Lombok accessors never become invented method nodes");
        assertEquals(1, doc.path("edges").size(), "Only the HTTP handled_by edge remains");
        assertEquals(List.of("data.getMissing()", "data.getName(1)", "data.setName(1)",
                "data.setName()", "data.isMissing()"), diagnosticExpressions(doc));
        assertTrue(diagnosticCodes(doc).stream().allMatch("CALL_UNRESOLVED"::equals));
    }

    @Test
    void erasedFqnParametersKeepNamesakesDistinctAndFallbackExplicit() throws Exception {
        JsonNode doc = JSON.valueToTree(enriched("signatures"));
        assertTrue(ids(doc).containsAll(Set.of("java:demo.Controller#same(a.Token)",
                "java:demo.Controller#same(b.Token)",
                "java:demo.Controller#arrays(a.Token[],java.util.List,java.lang.String[])",
                "java:demo.Controller#fallback(Missing)")));
        for (JsonNode node : doc.path("nodes")) if (node.path("kind").asText().equals("symbol")) {
            assertEquals(!node.path("methodName").asText().equals("fallback"),
                    node.path("paramTypesResolved").asBoolean(), node.path("id").asText());
        }
        assertEquals(List.of("PARAM_TYPE_UNRESOLVED"), diagnosticCodes(doc));
    }

    @Test
    void mapperOperationsGenericsDefaultAndUnknownSqlKeepTheirEvidence() throws Exception {
        JsonNode doc = JSON.valueToTree(HistoricalGolden.legacy(enriched("mappers")));
        List<JsonNode> accesses = edgesOfKind(doc, "accesses");
        assertEquals(8, accesses.size());
        for (String method : List.of("insert", "update", "delete")) {
            assertEquals("write", accessFrom(accesses, "java:demo.Controller#" + method + "()")
                    .path("operation").asText());
        }
        JsonNode read = accessFrom(accesses, "java:demo.Controller#read()");
        assertEquals("read", read.path("operation").asText());
        assertEquals(3, read.path("evidences").size(), "select/exists/count all retain their sites");
        assertEquals("unknown", accessFrom(accesses, "java:demo.Controller#unknown()")
                .path("operation").asText());
        assertEquals("read", accessFrom(accesses, "java:demo.Controller#supergeneric()")
                .path("operation").asText());
        assertEquals("read", accessFrom(accesses, "java:demo.GoodMapper#defaultRead()")
                .path("operation").asText(), "Implicit this in a Mapper default method");
        JsonNode sql = accessFrom(accesses, "java:demo.GoodMapper#custom()");
        assertEquals("unknown", sql.path("operation").asText());
        assertEquals("unresolved", sql.path("certainty").asText());
        assertEquals(Set.of("table:good_table"), idsContaining(doc, "table:"));
        assertFalse(ids(doc).stream().anyMatch(id -> id.contains("BaseMapper#")), "Library stubs are not project nodes");
        assertEquals(List.of("TABLE_NAME_UNRESOLVED", "SQL_NOT_ANALYZED", "TABLE_NAME_UNRESOLVED",
                "MAPPER_ENTITY_UNRESOLVED"), diagnosticCodes(doc));
        for (String method : List.of("raw", "noTable", "expression")) {
            assertFalse(accesses.stream().anyMatch(e -> e.path("from").asText()
                    .equals("java:demo.Controller#" + method + "()")), "No guessed entity/table for " + method);
        }
    }

    @Test
    void lombokReturnTypesPropagateThroughNestedCallsAndChooseRealOverloads() throws Exception {
        JsonNode doc = JSON.valueToTree(enriched("lombok-propagation"));
        assertEquals(Set.of("java:demo.Service#load(java.lang.Long)",
                "java:demo.Service#load(java.lang.String)"), idsContaining(doc, "java:demo.Service#load("));
        assertFalse(ids(doc).stream().anyMatch(id -> id.contains("#get")), "Synthetic accessors stay out of the graph");
        List<JsonNode> calls = edgesOfKind(doc, "calls");
        assertEquals(3, calls.size());
        for (JsonNode call : calls) {
            assertEquals("certain", call.path("certainty").asText());
            if (call.path("to").asText().equals("java:demo.Service#load(java.lang.Long)")) {
                assertEquals(2, call.path("evidences").size(), "Direct and nested Long getters select only Long overload");
                assertEquals(8, call.path("evidences").get(0).path("startLine").asInt());
                assertEquals(10, call.path("evidences").get(1).path("startLine").asInt());
            }
            if (call.path("to").asText().equals("java:demo.Service#load(java.lang.String)")) {
                assertEquals(9, call.path("evidence").path("startLine").asInt(), "OtherDTO.id is String, not Long");
            }
            if (call.path("to").asText().equals("java:demo.Controller#outer(java.lang.String)")) {
                assertEquals(3, call.path("evidences").size(), "Outermost call resolves using real Service return type");
            }
        }
        assertEquals(List.of("dto.setId(\"wrong\")", "dto.getMissing()", "dto.getId(1)"), diagnosticExpressions(doc));
        assertEquals(List.of("CALL_UNRESOLVED", "CALL_UNRESOLVED", "CALL_UNRESOLVED"), diagnosticCodes(doc));
    }

    @Test
    void defaultBodiesAndDynamicOverridesAreBothTraversedWithoutInventingSelfDispatch() throws Exception {
        JsonNode doc = JSON.valueToTree(enriched("default-dispatch"));
        List<JsonNode> implementations = edgesOfKind(doc, "implemented_by");
        assertEquals(2, implementations.size());
        for (JsonNode edge : implementations) {
            assertNotEquals(edge.path("from").asText(), edge.path("to").asText(), "Inherited default is not a self edge");
            if (edge.path("from").asText().equals("java:demo.OnlyOverride#f()")) {
                assertEquals("java:demo.FImpl#f()", edge.path("to").asText());
                assertEquals("certain", edge.path("certainty").asText());
            } else {
                assertEquals("java:demo.Mixed#g()", edge.path("from").asText());
                assertEquals("java:demo.GOverride#g()", edge.path("to").asText());
                assertEquals("ambiguous", edge.path("certainty").asText(), "Other concrete receiver inherits default");
            }
        }
        assertFalse(ids(doc).stream().anyMatch(id -> id.contains("GInherited#")), "No fabricated override for inherited default");
        assertEquals(5, idsContaining(doc, "java:demo.Body#").size(), "Default bodies, both overrides and orphan body are reached");
        assertEquals(List.of(), diagnosticCodes(doc), "A default with no concrete type is not a missing implementation");
    }

    @Test
    void canonicalSignatureCollisionRetroactivelyLowersBothHandlersAndEntrypointsOnly() throws Exception {
        Path root = FIXTURES.resolve("collision");
        Map<String, Object> input = http(root);
        byte[] before = IndexDocument.bytes(input);
        JsonNode lexical = JSON.valueToTree(input);
        assertEquals(3, idsContaining(lexical, "java:demo.Controller#same(").size(), "All three lexical declarations exist");
        JsonNode doc = JSON.valueToTree(CallChainAnalyzer.enrich(root, ROOTS, List.of(), input));
        assertArrayEquals(before, IndexDocument.bytes(input), "Collision back-propagation must not mutate input entrypoints");
        assertEquals(Set.of("java:demo.Controller#same(aliases.String)",
                "java:demo.Controller#same(java.lang.String)"), idsContaining(doc, "java:demo.Controller#same("));
        for (JsonNode node : doc.path("nodes")) {
            if (node.path("kind").asText().equals("entrypoint")) {
                assertEquals(node.path("path").asText().equals("/collision/jdk") ? "certain" : "unresolved",
                        node.path("certainty").asText(), "The first collision route must be lowered retroactively");
            }
            if (node.path("id").asText().equals("java:demo.Controller#same(aliases.String)")) {
                assertEquals(5, node.path("evidence").path("startLine").asInt(), "Retain first declaration evidence");
            }
        }
        for (JsonNode edge : edgesOfKind(doc, "handled_by")) {
            assertEquals(edge.path("to").asText().contains("java.lang.String") ? "certain" : "unresolved",
                    edge.path("certainty").asText());
        }
        assertEquals(List.of("SYMBOL_ID_COLLISION"), diagnosticCodes(doc));
        assertEquals(7, doc.path("diagnostics").get(0).path("evidence").path("startLine").asInt());
        assertEquals(8, doc.path("diagnostics").get(0).path("evidence").path("endLine").asInt());
    }

    @Test
    void standardChainSettersPropagateDeclaringGenericTypesAndRejectUnsupportedConfigurations() throws Exception {
        JsonNode doc = JSON.valueToTree(enriched("lombok-chain"));
        assertEquals(Set.of("java:demo.Service#accept(demo.Dto)", "java:demo.Service#acceptBase(demo.GenericDto)",
                "java:demo.Service#load(java.lang.Long)", "java:demo.Service#load(java.lang.String)"),
                idsContaining(doc, "java:demo.Service#"));
        assertFalse(ids(doc).stream().anyMatch(id -> id.contains("#get") || id.contains("#set")),
                "Even nested generated accessors do not invent method nodes");
        for (JsonNode edge : edgesOfKind(doc, "calls")) {
            assertEquals("certain", edge.path("certainty").asText());
            if (edge.path("to").asText().equals("java:demo.Service#load(java.lang.Long)")) {
                List<Integer> lines = new ArrayList<>();
                for (JsonNode evidence : edge.path("evidences")) lines.add(evidence.path("startLine").asInt());
                assertEquals(List.of(14, 17, 19, 21, 32), lines,
                        "Direct, chained, inherited generic, literal false getter and lexical outer configurations");
            }
            if (edge.path("to").asText().equals("java:demo.Service#acceptBase(demo.GenericDto)")) {
                assertEquals(18, edge.path("evidence").path("startLine").asInt(),
                        "Inherited setter returns GenericDto<Long>, not the more specific LongDto receiver");
            }
        }
        assertEquals(List.of("service.accept(plain.setId(6L))", "dto.setMissing(1L)", "dto.setId(\"wrong\")",
                "dto.setId(unknownValue)", "fluent.getId()", "prefixed.getId()", "unknown.setId(1L)",
                "unsupported.getId()", "dto.setId(\"bad\")", "dto.setId(\"bad\").getId()",
                "service.accept(dto.setFixed(7L))"), diagnosticExpressions(doc));
        List<String> reasons = new ArrayList<>();
        assertEquals(4, diagnosticCodes(doc).stream().filter("LOMBOK_CONFIG_UNSUPPORTED"::equals).count());
        for (JsonNode diagnostic : doc.path("diagnostics")) {
            if (diagnostic.path("code").asText().equals("CALL_UNRESOLVED")) reasons.add(diagnostic.path("reason").asText());
        }
        assertEquals(List.of("ARGUMENT_TYPE_UNRESOLVED", "SYMBOL_UNSOLVED", "SYMBOL_UNSOLVED",
                "ARGUMENT_TYPE_UNRESOLVED", "SYMBOL_UNSOLVED", "SYMBOL_UNSOLVED", "SYMBOL_UNSOLVED",
                "SYMBOL_UNSOLVED", "SYMBOL_UNSOLVED", "RECEIVER_TYPE_UNRESOLVED", "ARGUMENT_TYPE_UNRESOLVED"), reasons,
                "Void and unknown arguments, broken chain receiver and unsupported configurations stay unresolved");
    }

    private static JsonNode accessFrom(List<JsonNode> accesses, String from) {
        List<JsonNode> matching = accesses.stream().filter(e -> e.path("from").asText().equals(from)).toList();
        assertEquals(1, matching.size(), from);
        return matching.get(0);
    }

    @ParameterizedTest(name = "independent coverage metrics: {0}")
    @ValueSource(strings = {"collision", "default-dispatch", "dispatch", "lombok", "lombok-chain", "lombok-config", "lombok-log", "lombok-propagation", "mappers", "signatures"})
    void metricsCountReachableCallSitesNotGraphEdges(String name) throws Exception {
        Path root = FIXTURES.resolve(name);
        CallChainAnalyzer.AnalysisResult analysis = CallChainAnalyzer.analyze(root, ROOTS, List.of(), http(root));
        CallChainAnalyzer.Metrics metrics = analysis.metrics();
        long[] expected = switch (name) {
            case "collision" -> new long[] {0, 0, 0, 0};
            case "default-dispatch" -> new long[] {8, 8, 0, 0};
            case "dispatch" -> new long[] {12, 12, 0, 0};
            case "lombok" -> new long[] {10, 0, 5, 5};
            case "lombok-chain" -> new long[] {34, 8, 15, 11};
            case "lombok-config" -> new long[] {18, 2, 10, 6};
            case "lombok-log" -> new long[] {16, 11, 0, 5};
            case "lombok-propagation" -> new long[] {14, 6, 5, 3};
            case "mappers" -> new long[] {25, 25, 0, 0};
            case "signatures" -> new long[] {0, 0, 0, 0};
            default -> throw new AssertionError(name);
        };
        assertArrayEquals(expected, new long[] {metrics.totalCalls(), metrics.resolvedCalls(),
                metrics.lombokAccessorCalls(), metrics.unresolvedCalls()});
        assertEquals(metrics.totalCalls(), metrics.resolvedCalls() + metrics.lombokAccessorCalls() + metrics.unresolvedCalls());
        assertArrayEquals(HistoricalGolden.currentBytes(root.resolve("expected.json")), HistoricalGolden.legacyBytes(analysis.document()));
    }

    private static Set<String> ids(JsonNode document) {
        Set<String> result = new HashSet<>();
        for (JsonNode node : document.path("nodes")) result.add(node.path("id").asText());
        return result;
    }

    private static Set<String> idsContaining(JsonNode document, String part) {
        Set<String> result = new HashSet<>();
        for (String id : ids(document)) if (id.contains(part)) result.add(id);
        return result;
    }

    private static List<JsonNode> edgesOfKind(JsonNode document, String kind) {
        List<JsonNode> result = new ArrayList<>();
        for (JsonNode edge : document.path("edges")) if (edge.path("kind").asText().equals(kind)) result.add(edge);
        return result;
    }

    private static List<String> diagnosticCodes(JsonNode document) {
        List<String> result = new ArrayList<>();
        for (JsonNode d : document.path("diagnostics")) result.add(d.path("code").asText());
        return result;
    }

    private static List<String> diagnosticExpressions(JsonNode document) {
        List<String> result = new ArrayList<>();
        for (JsonNode d : document.path("diagnostics")) if (d.has("expression")) result.add(d.path("expression").asText());
        return result;
    }

    private static void checkGraphAndEvidence(JsonNode doc, Path root) throws IOException {
        Set<String> unique = new HashSet<>();
        List<String> nodeOrder = new ArrayList<>();
        for (JsonNode node : doc.path("nodes")) {
            String id = node.path("id").asText();
            assertTrue(unique.add(id), "Duplicate node ID: " + id);
            nodeOrder.add(id);
        }
        assertEquals(nodeOrder.stream().sorted().toList(), nodeOrder);
        List<String> edgeOrder = new ArrayList<>();
        for (JsonNode edge : doc.path("edges")) {
            assertTrue(unique.contains(edge.path("from").asText()), "Missing from node: " + edge);
            assertTrue(unique.contains(edge.path("to").asText()), "Missing to node: " + edge);
            edgeOrder.add(edge.path("from").asText() + "\u0000" + edge.path("to").asText()
                    + "\u0000" + edge.path("kind").asText());
        }
        assertEquals(edgeOrder.stream().sorted().toList(), edgeOrder);
        assertEquals(new HashSet<>(edgeOrder).size(), edgeOrder.size(), "Duplicate graph edges");
        checkEvidence(doc, root);
    }

    private static void checkEvidence(JsonNode value, Path root) throws IOException {
        if (value.isObject() && value.has("file") && value.has("startLine") && value.has("endLine")) {
            int start = value.path("startLine").asInt();
            int end = value.path("endLine").asInt();
            Path source = root.resolve(value.path("file").asText()).normalize();
            assertTrue(source.startsWith(root));
            assertTrue(start >= 1 && end >= start, "Invalid evidence range: " + value);
            assertTrue(end <= Files.readAllLines(source, StandardCharsets.UTF_8).size(), "Evidence past EOF: " + value);
        }
        if (value.isContainerNode()) for (JsonNode child : value) checkEvidence(child, root);
    }
}
