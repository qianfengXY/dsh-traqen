package io.traqen.javaindex;

import com.fasterxml.jackson.databind.*;
import com.networknt.schema.*;
import java.nio.file.*;
import java.nio.charset.StandardCharsets;
import java.util.*;
import org.junit.jupiter.api.*;
import static org.junit.jupiter.api.Assertions.*;

/** The fixture strings are parsed, never compiled or executed. */
class ConfigLinkageTest {
    Path root;
    @BeforeEach void fixtureRoot() throws Exception {
        Files.createDirectories(Path.of("target/tmp"));
        root = Files.createTempDirectory(Path.of("target/tmp"), "config-linkage-").toAbsolutePath().normalize();
    }
    private static final ObjectMapper JSON = new ObjectMapper();
    private static final List<String> ROOTS = List.of("src/main/java");
    private static final String HEADER = """
            package demo;
            import org.springframework.web.bind.annotation.RestController;
            import org.springframework.web.bind.annotation.GetMapping;
            import org.springframework.beans.factory.annotation.Value;
            @RestController class Controller {
            """;
    private void source(String path, String text) throws Exception {
        Path file = root.resolve("src/main/java/" + path); Files.createDirectories(file.getParent()); Files.writeString(file, text);
    }
    private JsonNode analyze(String code, String... configs) throws Exception {
        source("demo/Controller.java", code);
        var http = JavaHttpAnalyzer.analyze(root, ROOTS, "https://example.invalid/config.git", "0".repeat(40));
        var index = CallChainAnalyzer.analyze(root, ROOTS, List.of(), http, FrameworkRules.none(), List.of(), List.of(configs)).document();
        JsonNode doc = JSON.valueToTree(index);
        var schema = JsonSchemaFactory.getInstance(SpecVersion.VersionFlag.V202012).getSchema(JSON.readTree(Files.readAllBytes(Path.of("../contract/traqen-index.schema.json"))));
        assertEquals(Set.of(), schema.validate(doc));
        Set<String> ids = new HashSet<>(); doc.path("nodes").forEach(n -> assertTrue(ids.add(n.path("id").asText())));
        doc.path("edges").forEach(e -> { assertTrue(ids.contains(e.path("from").asText())); assertTrue(ids.contains(e.path("to").asText())); });
        return doc;
    }
    private static List<JsonNode> reads(JsonNode doc) {
        List<JsonNode> list = new ArrayList<>(); doc.path("edges").forEach(e -> { if (e.path("kind").asText().equals("reads_config")) list.add(e); }); return list;
    }
    private static Set<String> keys(JsonNode doc) {
        Set<String> keys = new TreeSet<>(); doc.path("nodes").forEach(n -> { if (n.path("kind").asText().equals("config")) keys.add(n.path("key").asText()); }); return keys;
    }
    private static JsonNode config(JsonNode doc, String key) {
        for (JsonNode n : doc.path("nodes")) if (n.path("id").asText().equals("config:" + key)) return n;
        fail("missing configuration key"); return null;
    }
    private static JsonNode withoutDefaults(JsonNode doc) {
        JsonNode projected = doc.deepCopy();
        projected.path("nodes").forEach(node -> ((com.fasterxml.jackson.databind.node.ObjectNode) node).remove("defaultValue"));
        return projected;
    }
    private static boolean diagnostic(JsonNode doc, String code) {
        for (JsonNode n : doc.path("diagnostics")) if (n.path("code").asText().equals(code)) return true; return false;
    }
    @Test void directFieldsAggregateReadEvidenceButIgnoreWritesAndShadows() throws Exception {
        JsonNode doc = analyze(HEADER + """
                @Value("${client.token:DEFAULT_MUST_NOT_ESCAPE}") String token;
                @GetMapping("/run") String run() {
                    token = "assigned";
                    String first = token;
                    return this.token;
                }
                @GetMapping("/shadow") String shadow(String token) { return token; }
                @GetMapping("/local") String local() { String token = "local"; return token; }
                }
                """);
        assertEquals(Set.of("client.token"), keys(doc)); assertEquals(1, reads(doc).size());
        assertTrue(config(doc, "client.token").path("hasDefault").asBoolean());
        assertEquals(2, reads(doc).get(0).path("evidences").size());
        assertEquals(6, config(doc, "client.token").path("declarations").get(0).path("startLine").asInt());
        assertTrue(diagnostic(doc, "CONFIG_FIELD_SHADOWED")); assertFalse(withoutDefaults(doc).toString().contains("DEFAULT_MUST_NOT_ESCAPE"));
        assertEquals("DEFAULT_MUST_NOT_ESCAPE", config(doc, "client.token").path("defaultValue").path("value").asText());
    }
    @Test void placeholdersAreDeterministicEvenInSpelAndDefaultsStayPrivate() throws Exception {
        JsonNode doc = analyze(HEADER + """
                @Value("#{'${a.key:PRIVATE_DEFAULT}' + '${b.key}'}") String mixed;
                @Value("${outer:${inner:PRIVATE_NESTED}}") String nested;
                @Value("${${selector}}") String dynamic;
                @Value("${broken") String broken;
                @GetMapping("/run") String run() { return mixed + nested + dynamic; }
                }
                """);
        assertEquals(Set.of("a.key", "b.key", "outer", "inner", "selector"), keys(doc));
        assertEquals(5, reads(doc).size()); assertTrue(diagnostic(doc, "CONFIG_VALUE_PARTIAL"));
        assertFalse(withoutDefaults(doc).toString().contains("PRIVATE_DEFAULT")); assertFalse(withoutDefaults(doc).toString().contains("PRIVATE_NESTED"));
    }
    @Test void constructorAndMethodParametersRetainBindings() throws Exception {
        JsonNode doc = analyze(HEADER + """
                final String token;
                Controller(@Value("${ctor.token}") String value) { this.token = value; }
                @GetMapping("/run") String run(@Value("${method.token:HIDDEN}") String input) { return token + input; }
                }
                """);
        assertEquals(Set.of("ctor.token", "method.token"), keys(doc)); assertEquals(2, reads(doc).size());
        assertFalse(withoutDefaults(doc).toString().contains("HIDDEN"));
    }
    @Test void unreachableDeclarationsAreKeptWithoutReaders() throws Exception {
        JsonNode doc = analyze(HEADER + """
                @Value("${unused.key}") String unused;
                @GetMapping("/run") void run() {}
                }
                """);
        assertEquals(1, keys(doc).size()); assertTrue(reads(doc).isEmpty()); assertEquals(0, config(doc, "unused.key").path("definedIn").size());
    }
    @Test void onlyExactEnvironmentTypeAndLiteralKeysCount() throws Exception {
        source("org/springframework/core/env/Environment.java", "package org.springframework.core.env; public interface Environment { String getProperty(String key); String getProperty(String key,String fallback); }");
        JsonNode doc = analyze(HEADER + """
                org.springframework.core.env.Environment env;
                @GetMapping("/run") String run(String key) { env.getProperty(key); return env.getProperty("env.token"); }
                String getProperty(String key) { return key; }
                @GetMapping("/other") String other() { return getProperty("not.config"); }
                }
                """);
        assertEquals(Set.of("env.token"), keys(doc)); assertEquals(1, reads(doc).size()); assertTrue(diagnostic(doc, "CONFIG_ENV_KEY_NON_LITERAL"));
    }
    private void properties(String code) throws Exception {
        source("demo/Props.java", """
                package demo;
                import lombok.Data;
                import org.springframework.boot.context.properties.ConfigurationProperties;
                """ + code);
    }
    @Test void lombokGettersNestedPropertiesCollectionsAndMaps() throws Exception {
        properties("""
                @Data @ConfigurationProperties(prefix="app.client") class Props {
                    private String myURLValue;
                    private boolean enabled;
                    private Nested nested;
                    private java.util.List<String> endpoints;
                    private java.util.Map<String,String> labels;
                    @Data static class Nested { private String clientID; }
                }
                """);
        JsonNode doc = analyze(HEADER + """
                Props props;
                @GetMapping("/run") String run() { props.isEnabled(); props.getEndpoints(); props.getLabels(); return props.getMyURLValue() + props.getNested().getClientID(); }
                }
                """);
        assertEquals(Set.of("app.client.my-url-value", "app.client.enabled", "app.client.nested.client-id", "app.client.endpoints", "app.client.labels"), keys(doc));
        assertEquals(5, reads(doc).size()); assertTrue(config(doc, "app.client.endpoints").path("dynamic").asBoolean()); assertTrue(config(doc, "app.client.labels").path("dynamic").asBoolean());
        assertFalse(doc.path("nodes").toString().contains("#getMyURLValue"));
    }
    @Test void explicitGetterAndAliasAreSupportedButUnbindableFieldsAreNot() throws Exception {
        properties("""
                @ConfigurationProperties(value="app") class Props {
                    private String token;
                    private String invisible;
                    public void setToken(String token) { this.token = token; }
                    public String getToken() { return token; }
                }
                """);
        JsonNode doc = analyze(HEADER + "Props props; @GetMapping(\"/run\") String run() { return props.getToken(); } }");
        assertEquals(Set.of("app.token"), keys(doc)); assertEquals(1, reads(doc).size()); assertTrue(diagnostic(doc, "CONFIG_PROPERTY_NOT_BINDABLE"));
    }
    @Test void unsupportedLombokOptionsNeverInventGettersOrBinding() throws Exception {
        properties("""
                @Data @lombok.experimental.Accessors(fluent=true) @ConfigurationProperties("app") class Props { private String token; }
                """);
        JsonNode doc = analyze(HEADER + "Props props; @GetMapping(\"/run\") String run() { return props.getToken(); } }");
        assertTrue(keys(doc).isEmpty()); assertTrue(reads(doc).isEmpty()); assertTrue(diagnostic(doc, "CONFIG_PROPERTY_NOT_BINDABLE"));
    }
    @Test void cyclicNestedTypesAreDiagnosedWithoutUnboundedExpansion() throws Exception {
        properties("@Data @ConfigurationProperties(\"app\") class Props { private String token; private Props nested; }");
        JsonNode doc = analyze(HEADER + "@GetMapping(\"/run\") void run() {} }");
        assertEquals(Set.of("app.token"), keys(doc)); assertTrue(diagnostic(doc, "CONFIG_PROPERTIES_CYCLE"));
    }
    @Test void explicitlyAuthorizedFilesSupplyOnlyKeyEvidenceAndAreDeterministic() throws Exception {
        Files.writeString(root.resolve("app.yaml"), "client:\n  token: FILE_SECRET_ONE\n---\nclient:\n  token: FILE_SECRET_TWO\n");
        String code = HEADER + "@Value(\"${client.token:DEFAULT_SECRET}\") String token; @GetMapping(\"/run\") String run() { return token; } }";
        JsonNode first = analyze(code, "app.yaml"), second = analyze(code, "app.yaml");
        assertEquals(first, second); assertEquals(2, config(first, "client.token").path("definedIn").size());
        assertFalse(first.toString().contains("FILE_SECRET")); assertFalse(withoutDefaults(first).toString().contains("DEFAULT_SECRET"));
        assertEquals(0, config(analyze(code), "client.token").path("definedIn").size());
    }
    @Test void foreignAnnotationsAreNotSpringAndExternalConfigurationIsDiagnosed() throws Exception {
        source("demo/Value.java", "package demo; public @interface Value { String value(); }");
        JsonNode doc = analyze("""
                package demo;
                import org.springframework.web.bind.annotation.RestController;
                import org.springframework.web.bind.annotation.GetMapping;
                @RestController class Controller {
                  @Value("${foreign.key}") String foreign;
                  @NacosValue("${external.key:EXTERNAL_PRIVATE}") String nacos;
                  @ApolloConfig Object apollo;
                  @GetMapping("/run") String run() { return foreign; }
                }
                """);
        assertTrue(keys(doc).isEmpty()); assertTrue(diagnostic(doc, "CONFIG_ANNOTATION_UNSUPPORTED")); assertFalse(doc.toString().contains("EXTERNAL_PRIVATE"));
    }
    @Test void unresolvedDiagnosticsNeverCopyLookupFallbackArguments() throws Exception {
        source("org/springframework/core/env/Environment.java", "package org.springframework.core.env; public interface Environment { String getProperty(String key,String fallback); }");
        JsonNode doc = analyze(HEADER + """
                org.springframework.core.env.Environment env;
                @GetMapping("/run") String run() { return unknown(env.getProperty("env.token", "LOOKUP_FALLBACK_PRIVATE")); }
                }
                """);
        assertEquals(Set.of("env.token"), keys(doc)); assertFalse(doc.toString().contains("LOOKUP_FALLBACK_PRIVATE"));
    }
    @Test void crossClassAndInheritedFieldReadsAreDiagnosedNotGuessed() throws Exception {
        source("demo/Parent.java", "package demo; class Parent { @org.springframework.beans.factory.annotation.Value(\"${parent.token}\") protected String token; }");
        JsonNode doc = analyze(HEADER.replace("class Controller", "class Controller extends Parent") + """
                Parent other;
                @GetMapping("/run") String run() { return token + this.token + other.token; }
                }
                """);
        assertEquals(Set.of("parent.token"), keys(doc)); assertTrue(reads(doc).isEmpty()); assertTrue(diagnostic(doc, "CONFIG_FIELD_ACCESS_UNCERTAIN"));
    }
    @Test void repeatedNestedTypeUsesReceiverChainToDisambiguatePrefix() throws Exception {
        properties("""
                @Data @ConfigurationProperties("app") class Props {
                  private Nested first; private Nested second;
                  @Data static class Nested { private String token; }
                }
                """);
        JsonNode doc = analyze(HEADER + """
                Props props;
                @GetMapping("/run") String run() { return props.getFirst().getToken(); }
                }
                """);
        assertEquals(Set.of("app.first.token", "app.second.token"), keys(doc)); assertEquals(1, reads(doc).size());
        assertEquals("config:app.first.token", reads(doc).get(0).path("to").asText());
    }
    @Test void changingOnlyConfigValuesAndDefaultsChangesOnlyAdditiveDefaults() throws Exception {
        Path yaml = root.resolve("app.yaml"), props = root.resolve("app.properties");
        Files.writeString(yaml, "app:\n  token: FIRST_PRIVATE_PAYLOAD\n");
        Files.writeString(props, "app.other=SECOND_PRIVATE_PAYLOAD\n");
        String body = HEADER + "@Value(\"${app.token:FIRST_PRIVATE_FALLBACK}\") String token; @GetMapping(\"/run\") String run() { return token; }}";
        JsonNode first = analyze(body, "app.yaml", "app.properties");
        Files.writeString(yaml, "app:\n  token: REPLACED_PRIVATE_PAYLOAD\n");
        Files.writeString(props, "app.other=OTHER_PRIVATE_PAYLOAD\n");
        JsonNode second = analyze(body.replace("FIRST_PRIVATE_FALLBACK", "REPLACED_PRIVATE_FALLBACK"), "app.yaml", "app.properties");
        assertArrayEquals(withoutDefaults(first).toString().getBytes(StandardCharsets.UTF_8), withoutDefaults(second).toString().getBytes(StandardCharsets.UTF_8));
        assertNotEquals(config(first, "app.token").path("defaultValue"), config(second, "app.token").path("defaultValue"));
    }
    @Test void anonymousConfigurationAnnotationsAreRedactedInUnresolvedCalls() throws Exception {
        JsonNode doc = analyze(HEADER + """
                @GetMapping("/run") Object run() {
                  return unknown(new Object() { @org.springframework.beans.factory.annotation.Value("${anon.token:ANON_FALLBACK_PRIVATE}") String token; });
                }
                }
                """);
        assertFalse(withoutDefaults(doc).toString().contains("ANON_FALLBACK_PRIVATE"));
    }
    @Test void anonymousInitializersDoNotReadOuterInjectedFields() throws Exception {
        JsonNode doc = analyze(HEADER + """
                @Value("${outer.token}") String token;
                @GetMapping("/run") Object run() { return new Object() { String token; { consume(this.token); } void consume(String x) {} }; }
                }
                """);
        assertEquals(Set.of("outer.token"), keys(doc)); assertTrue(reads(doc).isEmpty());
    }
    @Test void constructorShadowDoesNotInjectAnUnrelatedOuterField() throws Exception {
        JsonNode doc = analyze(HEADER + """
                String token;
                Controller(@Value("${ctor.token}") String p) { new Object() { String token; void fill(String p) { this.token=p; } }; }
                @GetMapping("/run") String run() { return this.token; }
                }
                """);
        assertEquals(Set.of("ctor.token"), keys(doc)); assertTrue(reads(doc).isEmpty()); assertTrue(diagnostic(doc, "CONFIG_CONSTRUCTOR_DECLARATION_ONLY"));
    }
    @Test void explicitNestedGetterBlocksLombokPrefixProof() throws Exception {
        properties("""
                @Data @ConfigurationProperties("app") class Props {
                  private Nested nested;
                  public Nested getNested() { return new Nested(); }
                  @Data static class Nested { private String token; }
                }
                """);
        JsonNode doc = analyze(HEADER + "Props props; @GetMapping(\"/run\") String run() { return props.getNested().getToken(); }}");
        assertEquals(Set.of("app.nested.token"), keys(doc)); assertTrue(reads(doc).isEmpty()); assertTrue(diagnostic(doc, "CONFIG_GETTER_AMBIGUOUS"));
    }
    @Test void qualifiedThisIsNotThePropertyFieldGetter() throws Exception {
        properties("""
                class Outer { String token;
                  @Data @ConfigurationProperties("app") class Props {
                    private String token;
                    public String getToken() { return Outer.this.token; }
                  }
                }
                """);
        JsonNode doc = analyze(HEADER + "Outer.Props props; @GetMapping(\"/run\") String run() { return props.getToken(); }}");
        assertEquals(Set.of("app.token"), keys(doc)); assertTrue(reads(doc).isEmpty());
    }
    @Test void environmentSubtypeOverloadsAndUnresolvedCallsAreNotGuessed() throws Exception {
        source("org/springframework/core/env/Environment.java", "package org.springframework.core.env; public interface Environment { String getProperty(String key); }");
        source("demo/Fake.java", "package demo; class Fake implements org.springframework.core.env.Environment { public String getProperty(String key) { return key; } public String getProperty(String key,int unrelated) { return key; } }");
        JsonNode doc = analyze(HEADER + """
                Fake fake; org.springframework.core.env.Environment env;
                @GetMapping("/run") String run() { return fake.getProperty("actual.token") + fake.getProperty("unrelated.token",42) + env.getProperty("unresolved.token",42); }
                }
                """);
        assertEquals(Set.of("actual.token"), keys(doc)); assertEquals(1, reads(doc).size());
        assertTrue(diagnostic(doc, "CONFIG_ENV_SIGNATURE_UNSUPPORTED")); assertTrue(diagnostic(doc, "CONFIG_ENV_CALL_UNRESOLVED"));
    }
    @Test void allStandardEnvironmentSignaturesAreProven() throws Exception {
        source("org/springframework/core/env/Environment.java", "package org.springframework.core.env; public interface Environment { String getProperty(String key); String getProperty(String key,String fallback); <T> T getProperty(String key,Class<T> type); <T> T getProperty(String key,Class<T> type,T fallback); }");
        JsonNode doc = analyze(HEADER + """
                org.springframework.core.env.Environment env;
                @GetMapping("/run") String run() { return env.getProperty("one.token") + env.getProperty("two.token", "") + env.getProperty("three.token", String.class) + env.getProperty("four.token", String.class, ""); }
                }
                """);
        assertEquals(Set.of("one.token", "two.token", "three.token", "four.token"), keys(doc)); assertEquals(4, reads(doc).size());
    }
    @Test void nullNestedInitializerAndPrivateExplicitSetterAreNotBindingProof() throws Exception {
        properties("""
                @Data @ConfigurationProperties("app") class Props {
                  private final Nested nested = null;
                  private String token; private void setToken(String token) { this.token=token; }
                  @Data static class Nested { private String secret; }
                }
                """);
        JsonNode doc = analyze(HEADER + "Props props; @GetMapping(\"/run\") String run() { return props.getToken(); }}");
        assertTrue(keys(doc).isEmpty()); assertTrue(reads(doc).isEmpty()); assertTrue(diagnostic(doc, "CONFIG_PROPERTY_NOT_BINDABLE"));
    }
    @Test void staticValueFieldIsDeclarationOnly() throws Exception {
        JsonNode doc = analyze(HEADER + "@Value(\"${static.token}\") static String token; @GetMapping(\"/run\") String run() { return token; }}");
        assertEquals(Set.of("static.token"), keys(doc)); assertTrue(reads(doc).isEmpty()); assertTrue(diagnostic(doc, "CONFIG_VALUE_UNSUPPORTED"));
    }
    @Test void kebabNamesHandleAcronymsAndUnderscores() {
        assertEquals("my-url-value", ConfigLinkage.kebab("myURLValue")); assertEquals("http-server", ConfigLinkage.kebab("HTTPServer"));
        assertEquals("url", ConfigLinkage.kebab("URL")); assertEquals("client-id", ConfigLinkage.kebab("clientID")); assertEquals("my-name", ConfigLinkage.kebab("my_name"));
    }
}
