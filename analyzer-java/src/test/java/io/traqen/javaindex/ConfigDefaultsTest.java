package io.traqen.javaindex;

import com.fasterxml.jackson.databind.*;
import com.fasterxml.jackson.databind.node.*;
import com.networknt.schema.*;
import java.nio.file.*;
import java.util.*;
import org.junit.jupiter.api.*;
import static org.junit.jupiter.api.Assertions.*;

/** All application source below is synthetic text: it is parsed, never compiled or executed. */
class ConfigDefaultsTest {
    private static final ObjectMapper JSON = new ObjectMapper();
    private static final List<String> ROOTS = List.of("src/main/java");
    private Path root;
    @BeforeEach void fixture() throws Exception {
        Files.createDirectories(Path.of("target/tmp"));
        root = Files.createTempDirectory(Path.of("target/tmp"), "defaults-").toAbsolutePath();
    }
    private void source(String path, String text) throws Exception {
        Path file = root.resolve("src/main/java/" + path);
        Files.createDirectories(file.getParent()); Files.writeString(file, text);
    }
    private JsonNode analyze() throws Exception {
        var http = JavaHttpAnalyzer.analyze(root, ROOTS, "https://example.invalid/defaults.git", "0".repeat(40));
        var document = CallChainAnalyzer.analyze(root, ROOTS, List.of(), http, FrameworkRules.none(), List.of(), List.of()).document();
        JsonNode result = JSON.valueToTree(document);
        assertValid(result);
        return result;
    }
    private void props(String imports, String fields) throws Exception {
        source("demo/Props.java", "package demo;\nimport lombok.Data;\nimport org.springframework.boot.context.properties.ConfigurationProperties;\n"
                + imports + "\n@Data @ConfigurationProperties(\"app\") class Props {\n" + fields + "\n}\n");
    }
    private static JsonNode config(JsonNode document, String key) {
        for (JsonNode node : document.path("nodes")) if (node.path("id").asText().equals("config:" + key)) return node;
        fail("Missing config: " + key); return null;
    }
    private static JsonNode value(JsonNode document, String key) { return config(document, key).path("defaultValue"); }
    private static void assertValid(JsonNode document) throws Exception {
        var schema = JsonSchemaFactory.getInstance(SpecVersion.VersionFlag.V202012)
                .getSchema(JSON.readTree(Files.readAllBytes(Path.of("../contract/traqen-index.schema.json"))));
        assertEquals(Set.of(), schema.validate(document));
    }
    @Test void directLiteralsRetainExactInitializerAndDoNotInferUninitializedJavaDefaults() throws Exception {
        props("", """
                private String text = "line\\nquoted\\\"";
                private boolean enabled = true;
                private int negative = -42;
                private long large = 9_000_000_000L;
                private double decimal = .25D;
                private char letter = 'R';
                private String nullable = null;
                private String formatted = ( /* preserve */ "raw" );
                private String missing;
                private int implicitZero;
                """);
        JsonNode doc = analyze();
        assertEquals("line\nquoted\"", value(doc, "app.text").path("value").asText());
        assertTrue(value(doc, "app.enabled").path("value").asBoolean());
        assertEquals(-42, value(doc, "app.negative").path("value").intValue());
        assertEquals(9_000_000_000L, value(doc, "app.large").path("value").longValue());
        assertEquals(.25, value(doc, "app.decimal").path("value").doubleValue());
        assertEquals("R", value(doc, "app.letter").path("value").asText());
        assertTrue(value(doc, "app.nullable").has("value")); assertTrue(value(doc, "app.nullable").path("value").isNull());
        assertEquals("( /* preserve */ \"raw\" )", value(doc, "app.formatted").path("expr").asText());
        assertFalse(config(doc, "app.missing").has("defaultValue"));
        assertFalse(config(doc, "app.implicit-zero").has("defaultValue"));
        assertEquals("src/main/java/demo/Props.java", value(doc, "app.text").path("evidence").path("file").asText());
    }
    @Test void constantsUseProjectSourcesAndTerminalDefinitionEvidence() throws Exception {
        source("constants/Defaults.java", """
                package constants;
                public class Defaults {
                    public static final String REFUND = "R";
                    public static final String ALIAS = REFUND;
                }
                """);
        props("import constants.Defaults;\nimport static constants.Defaults.REFUND;", """
                private static final String ORDER = "P";
                private String orderNoPrefix = ORDER;
                private String refundNoPrefix = Defaults.ALIAS;
                private String imported = REFUND;
                private String qualified = constants.Defaults.REFUND;
                """);
        JsonNode doc = analyze();
        for (String key : List.of("app.refund-no-prefix", "app.imported", "app.qualified")) {
            assertEquals("R", value(doc, key).path("value").asText());
            assertEquals("src/main/java/constants/Defaults.java", value(doc, key).path("evidence").path("file").asText());
            assertEquals(3, value(doc, key).path("evidence").path("startLine").intValue());
        }
        assertEquals("Defaults.ALIAS", value(doc, "app.refund-no-prefix").path("expr").asText());
        assertEquals("P", value(doc, "app.order-no-prefix").path("value").asText());
    }
    @Test void unresolvedMutableCyclesComputationsAndConstructionAreExpressionOnly() throws Exception {
        props("", """
                private static String MUTABLE = "not-a-constant";
                private static final String A = B;
                private static final String B = A;
                private String mutable = MUTABLE;
                private String cyclic = A;
                private String external = Unknown.DEFAULT;
                private String computed = "a" + "b";
                private String invoked = System.getenv("PRIVATE_ENV_NEVER_READ");
                private java.util.List<String> collection = java.util.List.of("a");
                """);
        JsonNode doc = analyze();
        for (String key : List.of("mutable", "cyclic", "external", "computed", "invoked", "collection")) {
            JsonNode fact = value(doc, "app." + key);
            assertTrue(fact.has("expr"), key); assertFalse(fact.has("value"), key); assertTrue(fact.has("evidence"), key);
        }
        assertFalse(doc.path("diagnostics").toString().contains("PRIVATE_ENV_NEVER_READ"));
    }
    @Test void nestedTypesAndStaticWildcardConstantsResolveWithoutCrossingAmbiguousImports() throws Exception {
        source("constants/One.java", "package constants; public interface One { String TOKEN = \"one\"; }");
        source("constants/Two.java", "package constants; public interface Two { String TOKEN = \"two\"; }");
        props("import static constants.One.*;\nimport static constants.Two.*;", """
                private String ambiguous = TOKEN;
                private static final String OUTER = "outer";
                private Nested nested;
                @Data static class Nested { private String token = OUTER; }
                """);
        JsonNode doc = analyze();
        assertFalse(value(doc, "app.ambiguous").has("value"));
        assertEquals("outer", value(doc, "app.nested.token").path("value").asText());
    }
    @Test void expressionFieldsShadowTypeQualifiersAndNeverBorrowAnUnrelatedConstant() throws Exception {
        source("constants/Defaults.java", "package constants; public class Defaults { public static final String TOKEN = \"wrong\"; }");
        source("demo/Other.java", "package demo; class Other { String TOKEN; }");
        props("import constants.Defaults;", "private Other Defaults;\nprivate String token = Defaults.TOKEN;");
        JsonNode doc = analyze();
        assertEquals("Defaults.TOKEN", value(doc, "app.token").path("expr").asText());
        assertFalse(value(doc, "app.token").has("value"));
    }
    @Test void valueFallbackStringsAreNotGuessedIntoRuntimeTypesAndInitializerNeverOverridesThem() throws Exception {
        source("demo/Config.java", """
                package demo;
                import org.springframework.beans.factory.annotation.Value;
                class Config {
                  @Value("${flag:false}") boolean flag = true;
                  @Value(value="${empty:}") String empty;
                  @Value("${colon:https://host:8443/path}") String colon;
                  @Value("${outer:${inner:fallback}}") String nested;
                  @Value("${spel:#{null}}") String spel;
                  @Value("${absent}") String absent = "initializer-is-not-the-fallback";
                  Config(@Value("${ctor:constructor}") String arg) {}
                  void take(@Value("${param:parameter}") String arg) {}
                }
                """);
        JsonNode doc = analyze();
        assertTrue(value(doc, "flag").path("value").isTextual());
        assertEquals("false", value(doc, "flag").path("expr").asText());
        assertEquals("false", value(doc, "flag").path("value").asText());
        assertEquals("", value(doc, "empty").path("value").asText());
        assertEquals("https://host:8443/path", value(doc, "colon").path("value").asText());
        assertEquals("${inner:fallback}", value(doc, "outer").path("expr").asText());
        assertFalse(value(doc, "outer").has("value")); assertEquals("fallback", value(doc, "inner").path("value").asText());
        assertFalse(value(doc, "spel").has("value")); assertFalse(config(doc, "absent").has("defaultValue"));
        assertEquals("constructor", value(doc, "ctor").path("value").asText());
        assertEquals("parameter", value(doc, "param").path("value").asText());
    }
    @Test void conflictingDefaultsDoNotChooseAnArbitraryDeclaration() throws Exception {
        source("demo/Config.java", """
                package demo; import org.springframework.beans.factory.annotation.Value;
                class Config {
                  @Value("${conflict:one}") String one;
                  @Value("${conflict:two}") String two;
                  @Value("${agree:same}") String a;
                  @Value("${agree:same}") String b;
                }
                """);
        JsonNode doc = analyze();
        assertFalse(config(doc, "conflict").has("defaultValue"));
        assertEquals("same", value(doc, "agree").path("value").asText());
    }
    @Test void standaloneIncrementalUpgradeUsesExactlyTheActualAnalyzerDefaultLogic() throws Exception {
        props("", "private static final String DEFAULT = \"R\";\nprivate String refundNoPrefix = DEFAULT;\nprivate int max = 42;");
        JsonNode expected = analyze(), old = expected.deepCopy();
        // This standalone historical T46b upgrade intentionally remains pinned to 0.10.1.
        ((ObjectNode)expected).put("schemaVersion", "0.10.1"); ((ObjectNode)expected.path("analyzer")).put("version", "0.10.1");
        ((ObjectNode)old).put("schemaVersion", "0.10"); ((ObjectNode)old.path("analyzer")).put("version", "0.10.0");
        old.path("nodes").forEach(node -> ((ObjectNode) node).remove("defaultValue"));
        Path baseline = root.resolve("old-index.json"), upgraded = root.resolve("upgraded.json");
        byte[] bytes = JSON.writeValueAsBytes(old); Files.write(baseline, bytes);
        ConfigDefaults.main(new String[] {baseline.toString(), root.toString(), upgraded.toString()});
        assertEquals(expected, JSON.readTree(Files.readAllBytes(upgraded)));
        assertArrayEquals(bytes, Files.readAllBytes(baseline));
        assertThrows(java.io.IOException.class, () -> ConfigDefaults.main(new String[] {baseline.toString(), root.toString(), baseline.toString()}));
        assertArrayEquals(bytes, Files.readAllBytes(baseline));
        Path alias = root.resolve("old-alias.json"); Files.createSymbolicLink(alias, baseline);
        assertThrows(java.io.IOException.class, () -> ConfigDefaults.main(new String[] {baseline.toString(), root.toString(), alias.toString()}));
        assertArrayEquals(bytes, Files.readAllBytes(baseline));
    }
    @Test void schemaAllowsOnlyTheAdditiveConfigFactAndScalarValues() throws Exception {
        props("", "private String token = \"R\";"); JsonNode doc = analyze();
        ObjectNode fact = (ObjectNode) value(doc, "app.token");
        for (String invalid : List.of("missing-expr", "array", "object", "unknown", "invalid-evidence")) {
            JsonNode changed = doc.deepCopy(); ObjectNode target = (ObjectNode) value(changed, "app.token");
            switch (invalid) {
                case "missing-expr" -> target.remove("expr");
                case "array" -> target.putArray("value");
                case "object" -> target.putObject("value");
                case "unknown" -> target.put("unsupported", true);
                case "invalid-evidence" -> ((ObjectNode) target.path("evidence")).put("startLine", 0);
                default -> throw new AssertionError(invalid);
            }
            assertThrows(AssertionError.class, () -> assertValid(changed), invalid);
        }
        assertEquals("R", fact.path("value").asText());
    }
}
