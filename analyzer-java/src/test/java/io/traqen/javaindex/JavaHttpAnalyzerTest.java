package io.traqen.javaindex;

import com.fasterxml.jackson.databind.JsonNode;
import com.fasterxml.jackson.databind.ObjectMapper;
import com.fasterxml.jackson.databind.node.ObjectNode;
import com.networknt.schema.JsonSchema;
import com.networknt.schema.JsonSchemaFactory;
import com.networknt.schema.SpecVersion;
import java.io.IOException;
import java.nio.charset.StandardCharsets;
import java.nio.file.Files;
import java.nio.file.Path;
import java.util.ArrayList;
import java.util.Comparator;
import java.util.HashSet;
import java.util.List;
import java.util.Map;
import java.util.Set;
import java.util.function.Consumer;
import java.util.stream.Stream;
import org.junit.jupiter.api.Test;
import org.junit.jupiter.params.ParameterizedTest;
import org.junit.jupiter.params.provider.Arguments;
import org.junit.jupiter.params.provider.MethodSource;
import static org.junit.jupiter.api.Assertions.*;

/** Source-only synthetic fixtures: these Java sources are parsed, never compiled or executed. */
class JavaHttpAnalyzerTest {
    private static final String REPO = "https://example.invalid/fixture.git";
    private static final String COMMIT = "0".repeat(40);
    private static final ObjectMapper JSON = new ObjectMapper();
    private static final Path MODULE = Path.of("").toAbsolutePath().normalize();
    private static final Path FIXTURES = MODULE.resolve("src/test/resources/fixtures");
    private static final List<String> NAMES = List.of(
            "alias-conflict", "cartesian", "class-only-path", "custom-class-mapping",
            "duplicate-normalized", "foreign-annotations",
            "generic-array-varargs", "http-method-inheritance", "local-annotation-shadow",
            "multi-roots", "multiple-class-mappings", "multiple-method-mappings", "nested",
            "no-java-inheritance", "non-controller", "qualified-unicode", "syntax-error",
            "unmodeled-condition", "unresolved-base", "unresolved-method", "verbs");

    private record Fixture(String name, List<String> roots) {
        Path root() { return FIXTURES.resolve(name); }
        Path expected() { return root().resolve("expected.json"); }
        @Override public String toString() { return name; }
    }

    static Stream<Fixture> fixtures() {
        return NAMES.stream().map(name -> new Fixture(name, name.equals("multi-roots")
                ? List.of("src/main/java/a", "src/main/java/b") : List.of("src/main/java")));
    }

    private static Map<String, Object> analyze(Fixture fixture) throws IOException {
        return JavaHttpAnalyzer.analyze(fixture.root(), fixture.roots(), REPO, COMMIT);
    }

    private static byte[] actual(Fixture fixture) throws IOException {
        return IndexDocument.bytes(analyze(fixture));
    }

    private static JsonSchema schema() throws IOException {
        JsonNode definition = JSON.readTree(Files.readAllBytes(
                MODULE.resolve("../contract/traqen-index.schema.json").normalize()));
        assertEquals("https://json-schema.org/draft/2020-12/schema", definition.path("$schema").asText());
        return JsonSchemaFactory.getInstance(SpecVersion.VersionFlag.V202012).getSchema(definition);
    }

    @ParameterizedTest(name = "golden: {0}")
    @MethodSource("fixtures")
    void matchesCompleteIndependentlyAuthoredGolden(Fixture fixture) throws IOException {
        byte[] expected = HistoricalGolden.currentBytes(fixture.expected());
        byte[] actual = actual(fixture);
        // Check the entire serialized document, including key order, UTF-8 and the final LF.
        assertArrayEquals(expected, HistoricalGolden.legacyBytes(actual), fixture.name());
    }

    @Test
    void everyFixtureAndGoldenConformsToDraft202012Schema() throws IOException {
        JsonSchema schema = schema();
        for (Fixture fixture : fixtures().toList()) {
            assertEquals(Set.of(), schema.validate(JSON.readTree(actual(fixture))), "output: " + fixture);
            assertEquals(Set.of(), schema.validate(JSON.readTree(HistoricalGolden.currentBytes(fixture.expected()))),
                    "golden: " + fixture);
        }
    }

    @Test
    void sameInputProducesIdenticalBytesTwiceForEveryFixture() throws IOException {
        for (Fixture fixture : fixtures().toList()) {
            byte[] first = actual(fixture);
            byte[] second = actual(fixture);
            assertArrayEquals(first, second, fixture.name());
            String text = new String(first, StandardCharsets.UTF_8);
            assertTrue(text.endsWith("\n"), fixture.name());
            assertFalse(text.endsWith("\n\n"), fixture.name());
            assertFalse(text.contains("\r"), fixture.name());
            assertFalse(text.contains(MODULE.toString()), "No host paths: " + fixture);
            assertArrayEquals(first, text.getBytes(StandardCharsets.UTF_8), "UTF-8: " + fixture);
        }
    }

    @Test
    void scanRootOrderDuplicatesAndDotNormalizationDoNotChangeBytes() throws IOException {
        Fixture fixture = new Fixture("multi-roots", List.of("src/main/java/a", "src/main/java/b"));
        byte[] canonical = actual(fixture);
        byte[] reordered = IndexDocument.bytes(JavaHttpAnalyzer.analyze(fixture.root(),
                List.of("src/main/java/b", "src/main/java/a/.", "src/main/java/b", "src/main/java/a"),
                REPO, COMMIT));
        assertArrayEquals(HistoricalGolden.currentBytes(fixture.expected()), HistoricalGolden.legacyBytes(reordered));
        assertArrayEquals(canonical, reordered);
    }

    @Test
    void overlappingScanRootsDoNotDuplicateFilesNodesEdgesOrDiagnostics() throws IOException {
        Fixture fixture = new Fixture("unresolved-method", List.of("src/main/java"));
        Map<String, Object> one = analyze(fixture);
        // Different declared roots legitimately change source.scanRoots, not extraction facts.
        Map<String, Object> overlapping = JavaHttpAnalyzer.analyze(fixture.root(),
                List.of("src/main/java", "src/main/java/.", "src/main/java"), REPO, COMMIT);
        assertArrayEquals(IndexDocument.bytes(one), IndexDocument.bytes(overlapping));
        Fixture split = new Fixture("multi-roots", List.of("src/main/java/a", "src/main/java/b"));
        Map<String, Object> splitDocument = analyze(split);
        Map<String, Object> parentAndChildren = JavaHttpAnalyzer.analyze(split.root(),
                List.of("src/main/java/b", "src/main/java", "src/main/java/a"), REPO, COMMIT);
        for (String field : List.of("nodes", "edges", "diagnostics")) {
            assertEquals(splitDocument.get(field), parentAndChildren.get(field), field);
        }
        assertEquals(List.of("src/main/java", "src/main/java/a", "src/main/java/b"),
                ((Map<?, ?>) parentAndChildren.get("source")).get("scanRoots"));
    }

    @Test
    void metadataIsProvidedWithoutGitRepositoryOrHostState() throws IOException {
        Fixture fixture = fixtures().filter(f -> f.name().equals("nested")).findFirst().orElseThrow();
        Map<String, Object> result = JavaHttpAnalyzer.analyze(fixture.root(), fixture.roots(), REPO, "a".repeat(40));
        JsonNode document = JSON.valueToTree(result);
        assertEquals(REPO, document.path("source").path("repo").asText());
        assertEquals("a".repeat(40), document.path("source").path("commit").asText());
        assertEquals(JSON.valueToTree(analyze(fixture).get("nodes")), document.path("nodes"));
        assertFalse(Files.exists(fixture.root().resolve(".git")));
    }

    @Test
    void graphReferencesSortingAndEvidenceRangesAreConsistent() throws IOException {
        for (Fixture fixture : fixtures().toList()) {
            JsonNode document = JSON.readTree(actual(fixture));
            List<String> nodeIds = new ArrayList<>();
            Set<String> uniqueIds = new HashSet<>();
            for (JsonNode node : document.path("nodes")) {
                String id = node.path("id").asText();
                nodeIds.add(id);
                assertTrue(uniqueIds.add(id), "Duplicate ID: " + id);
                if (node.path("kind").asText().equals("entrypoint")) {
                    JsonNode declarations = node.path("declarations");
                    assertEquals(declarations.get(0), node.path("declaredIn"));
                    List<String> evidenceKeys = new ArrayList<>();
                    for (JsonNode declaration : declarations) evidenceKeys.add(evidenceKey(declaration));
                    assertSorted(evidenceKeys, fixture.name() + " declarations");
                }
            }
            assertSorted(nodeIds, fixture.name() + " nodes");
            List<String> edgeKeys = new ArrayList<>();
            for (JsonNode edge : document.path("edges")) {
                assertTrue(uniqueIds.contains(edge.path("from").asText()), "Missing from node");
                assertTrue(uniqueIds.contains(edge.path("to").asText()), "Missing to node");
                edgeKeys.add(edge.path("from").asText() + "\u0000" + edge.path("to").asText()
                        + "\u0000" + edge.path("kind").asText());
            }
            assertSorted(edgeKeys, fixture.name() + " edges");
            List<String> diagnosticKeys = new ArrayList<>();
            for (JsonNode diagnostic : document.path("diagnostics")) {
                JsonNode evidence = diagnostic.path("evidence");
                diagnosticKeys.add(evidence.path("file").asText() + "\u0000"
                        + String.format(java.util.Locale.ROOT, "%010d", evidence.path("startLine").asInt())
                        + "\u0000" + diagnostic.path("code").asText());
            }
            assertSorted(diagnosticKeys, fixture.name() + " diagnostics");
            checkAllEvidence(document, fixture);
        }
    }

    private static String evidenceKey(JsonNode evidence) {
        return evidence.path("file").asText() + "\u0000" + String.format(java.util.Locale.ROOT,
                "%010d:%010d", evidence.path("startLine").asInt(), evidence.path("endLine").asInt());
    }

    private static void assertSorted(List<String> actual, String label) {
        assertEquals(actual.stream().sorted(Comparator.naturalOrder()).toList(), actual, label);
    }

    private static void checkAllEvidence(JsonNode node, Fixture fixture) throws IOException {
        if (node.isObject() && node.has("file") && node.has("startLine") && node.has("endLine")) {
            int start = node.path("startLine").asInt();
            int end = node.path("endLine").asInt();
            Path source = fixture.root().resolve(node.path("file").asText());
            assertTrue(start >= 1 && end >= start, "Reversed evidence range: " + node);
            assertTrue(end <= Files.readAllLines(source, StandardCharsets.UTF_8).size(),
                    "Evidence outside source: " + node);
        }
        if (node.isContainerNode()) {
            for (JsonNode child : node) checkAllEvidence(child, fixture);
        }
    }

    static Stream<Arguments> invalidDocuments() {
        return Stream.of(
                invalid("missing required field", d -> d.remove("nodes")),
                invalid("wrong schema version", d -> d.put("schemaVersion", "9.9")),
                invalid("unknown property", d -> d.put("timestamp", "forbidden")),
                invalid("invalid commit", d -> ((ObjectNode) d.get("source")).put("commit", "HEAD")),
                invalid("absolute scan root", d -> ((ObjectNode) d.get("source")).putArray("scanRoots").add("/src/main/java")),
                invalid("parent scan root", d -> ((ObjectNode) d.get("source")).putArray("scanRoots").add("../src/main/java")),
                invalid("backslash scan root", d -> ((ObjectNode) d.get("source")).putArray("scanRoots").add("src\\main\\java")),
                invalid("duplicate scan roots", d -> ((ObjectNode) d.get("source")).putArray("scanRoots")
                        .add("src/main/java").add("src/main/java")),
                invalid("invalid HTTP method", d -> ((ObjectNode) d.get("nodes").get(0)).put("httpMethod", "CONNECT")),
                invalid("invalid protocol", d -> ((ObjectNode) d.get("nodes").get(0)).put("protocol", "grpc")),
                invalid("zero evidence line", d -> ((ObjectNode) d.get("nodes").get(0).get("declaredIn")).put("startLine", 0)),
                invalid("absolute evidence path", d -> ((ObjectNode) d.get("nodes").get(0).get("declaredIn")).put("file", "/Fixture.java")),
                invalid("empty declarations", d -> ((ObjectNode) d.get("nodes").get(0)).putArray("declarations")),
                invalid("resolved path with pathInputs", d -> ((ObjectNode) d.get("nodes").get(0)).putArray("pathInputs")),
                invalid("invalid edge origin", d -> ((ObjectNode) d.get("edges").get(0)).put("origin", "guessed")),
                invalid("invalid edge certainty", d -> ((ObjectNode) d.get("edges").get(0)).put("certainty", "maybe")),
                invalid("missing symbol paramTypes", d -> {
                    for (JsonNode node : d.path("nodes")) {
                        if (node.path("kind").asText().equals("symbol")) ((ObjectNode) node).remove("paramTypes");
                    }
                }),
                invalid("unknown evidence property", d -> ((ObjectNode) d.get("edges").get(0).get("evidence")).put("column", 1))
        );
    }

    private static Arguments invalid(String label, Consumer<ObjectNode> mutation) {
        return Arguments.of(label, mutation);
    }

    @ParameterizedTest(name = "schema rejects: {0}")
    @MethodSource("invalidDocuments")
    void schemaRejectsInvalidObjects(String label, Consumer<ObjectNode> mutation) throws IOException {
        ObjectNode document = (ObjectNode) JSON.readTree(HistoricalGolden.currentBytes(
                FIXTURES.resolve("verbs/expected.json")));
        JsonSchema schema = schema();
        assertTrue(schema.validate(document).isEmpty(), "Negative case must start with a valid document");
        mutation.accept(document);
        assertFalse(schema.validate(document).isEmpty(), label);
    }

    static Stream<Arguments> unsafeRoots() {
        return Stream.of(
                Arguments.of("empty", List.<String>of()),
                Arguments.of("outside source layout", List.of("src/test/java")),
                Arguments.of("parent traversal", List.of("../src/main/java")),
                Arguments.of("absolute", List.of(FIXTURES.resolve("nested/src/main/java").toString())),
                Arguments.of("forbidden generated directory", List.of("target/src/main/java")),
                Arguments.of("forbidden git directory", List.of(".git/src/main/java")),
                Arguments.of("nonexistent", List.of("missing/src/main/java"))
        );
    }

    @ParameterizedTest(name = "reject scan root: {0}")
    @MethodSource("unsafeRoots")
    void refusesInvalidScanRootsBeforeReadingSources(String label, List<String> roots) {
        assertThrows(IOException.class, () -> JavaHttpAnalyzer.analyze(
                FIXTURES.resolve("nested"), roots, REPO, COMMIT), label);
    }
}
