package io.traqen.javaindex;

import com.fasterxml.jackson.databind.JsonNode;
import com.fasterxml.jackson.databind.ObjectMapper;
import com.networknt.schema.JsonSchemaFactory;
import com.networknt.schema.SpecVersion;
import java.io.IOException;
import java.nio.file.*;
import java.util.*;
import org.junit.jupiter.api.Test;
import static org.junit.jupiter.api.Assertions.*;

/** All Java fixture strings are static input data: never compiled or executed. */
class TestLinkageTest {
    private static final ObjectMapper JSON = new ObjectMapper();
    private static final List<String> SOURCES = List.of("src/main/java");
    private static final String TESTS = "src/test/java";

    private Path fixture() throws IOException {
        Path base = Path.of("target", "tmp").toAbsolutePath();
        Files.createDirectories(base);
        Path root = Files.createTempDirectory(base, "test-linkage-");
        put(root, "src/main/java/demo/Service.java", """
                package demo;
                public class Service {
                  public String work() { return downstream(); }
                  public String downstream() { return "not executed"; }
                  public String other() { return "other"; }
                }
                """);
        return root;
    }
    private static void put(Path root, String file, String text) throws IOException {
        Path path = root.resolve(file); Files.createDirectories(path.getParent()); Files.writeString(path, text);
    }
    private static CallChainAnalyzer.AnalysisResult result(Path root, List<String> tests) throws IOException {
        return CallChainAnalyzer.analyze(root, SOURCES, List.of(),
                JavaHttpAnalyzer.analyze(root, SOURCES, "https://example.invalid/synthetic.git", "0".repeat(40)), FrameworkRules.none(), tests);
    }
    private static JsonNode analyze(Path root) throws IOException { return JSON.valueToTree(result(root, List.of(TESTS)).document()); }
    private static Set<String> ids(JsonNode document) {
        Set<String> ids = new TreeSet<>(); document.path("nodes").forEach(n -> ids.add(n.path("id").asText())); return ids;
    }
    private static List<JsonNode> edges(JsonNode document, String kind) {
        List<JsonNode> result = new ArrayList<>(); document.path("edges").forEach(e -> { if (e.path("kind").asText().equals(kind)) result.add(e); }); return result;
    }
    private static Set<String> codes(JsonNode document) {
        Set<String> result = new TreeSet<>(); document.path("diagnostics").forEach(d -> result.add(d.path("code").asText())); return result;
    }
    private static List<String> keys(JsonNode value) {
        List<String> result = new ArrayList<>(); value.fieldNames().forEachRemaining(result::add); return result;
    }
    private static JsonNode exercise(JsonNode document, String test, String target, boolean mocked) {
        return edges(document, "exercises").stream().filter(e -> e.path("from").asText().equals("test:demo." + test)
                && e.path("to").asText().equals("java:demo.Service#" + target + "()") && e.path("mocked").asBoolean() == mocked)
                .findFirst().orElseThrow(() -> new AssertionError("Missing exercises " + test + " -> " + target + ", mocked=" + mocked + "\n" + document));
    }

    @Test void exactJunitIdentitiesHelpersAndFirstProductionBoundaryAreDeterministic() throws Exception {
        Path root = fixture();
        put(root, TESTS + "/demo/Tests.java", """
                package demo;
                import org.junit.jupiter.api.Test;
                import org.junit.jupiter.api.RepeatedTest;
                import org.junit.jupiter.params.ParameterizedTest;
                class Tests {
                  @Test void direct() { new Service().work(); }
                  @ParameterizedTest void parameterized(int ignored) { first(); }
                  @RepeatedTest(2) void repeated() { Runnable r = () -> new Service().other(); }
                  @org.junit.jupiter.api.Test void qualified() { first(); }
                  void first() { second(); }
                  void second() { first(); new Service().work(); unknown(); }
                  void neverCalled() { new Service().other(); }
                }
                """);
        put(root, TESTS + "/demo/Wildcard.java", "package demo; import org.junit.jupiter.api.*; class Wildcard { @Test void star() { new Service().work(); } }");
        put(root, TESTS + "/demo/Junit4.java", "package demo; import org.junit.Test; class Junit4 { @Test void old() { new Service().work(); } }");
        put(root, TESTS + "/other/Custom.java", "package other; @interface Test {} class Custom { @Test void fake() { new demo.Service().work(); } }");
        JsonNode doc = analyze(root);
        assertEquals(Set.of("test:demo.Tests#direct", "test:demo.Tests#parameterized", "test:demo.Tests#repeated",
                "test:demo.Tests#qualified", "test:demo.Wildcard#star"), ids(doc).stream().filter(id -> id.startsWith("test:")).collect(java.util.stream.Collectors.toSet()));
        assertEquals(5, edges(doc, "exercises").size());
        assertEquals(1, edges(doc, "calls").size());
        assertTrue(edges(doc, "calls").stream().anyMatch(e -> e.path("from").asText().equals("java:demo.Service#work()")
                && e.path("to").asText().equals("java:demo.Service#downstream()")));
        // T47 emits otherwise hidden helper declarations solely to own their diagnostics.
        for (JsonNode node : doc.path("nodes")) if (node.path("id").asText().startsWith("java:demo.Tests#")) {
            assertTrue(node.path("unresolvedCalls").size() > 0, "Only diagnostic-owning helper declarations are added");
            assertFalse(edges(doc, "calls").stream().anyMatch(e -> e.path("from").equals(node.path("id")) || e.path("to").equals(node.path("id"))),
                    "A diagnostic owner never invents test-helper reachability");
        }
        assertTrue(codes(doc).contains("CALL_UNRESOLVED"));
        assertTrue(codes(doc).contains("TEST_ANNOTATION_UNRESOLVED"));
        exercise(doc, "Tests#parameterized", "work", false);
        exercise(doc, "Tests#repeated", "other", false);
        for (JsonNode node : doc.path("nodes")) if (node.path("kind").asText().equals("test"))
            assertEquals(List.of("id", "kind", "className", "methodName", "evidence"), keys(node));
        for (JsonNode edge : edges(doc, "exercises")) {
            assertEquals(List.of("from", "to", "kind", "origin", "certainty", "evidence", "mocked"), keys(edge));
            assertEquals("derived", edge.path("origin").asText()); assertEquals("certain", edge.path("certainty").asText());
        }
        var first = result(root, List.of(TESTS)); var second = result(root, List.of(TESTS));
        assertArrayEquals(IndexDocument.bytes(first.document()), IndexDocument.bytes(second.document()));
        assertEquals(first.metrics(), second.metrics());
        var schema = JsonSchemaFactory.getInstance(SpecVersion.VersionFlag.V202012)
                .getSchema(JSON.readTree(Files.readAllBytes(Path.of("../contract/traqen-index.schema.json"))));
        assertEquals(Set.of(), schema.validate(doc));
        assertEquals(first.metrics().totalCalls(), first.metrics().resolvedCalls() + first.metrics().lombokAccessorCalls() + first.metrics().unresolvedCalls());
    }

    @Test void conservativeMockProvenancePreservesRealAndMockedEdgesAndSites() throws Exception {
        Path root = fixture();
        put(root, TESTS + "/org/mockito/Mockito.java", """
                package org.mockito;
                public class Mockito {
                  public static <T> T mock(Class<T> type) { return null; }
                  public static <T> T verify(T value) { return value; }
                  public static <T> T when(T value) { return value; }
                }
                """);
        put(root, TESTS + "/demo/Mocks.java", """
                package demo;
                import org.junit.jupiter.api.Test;
                import org.mockito.Mock;
                import org.mockito.InjectMocks;
                import org.mockito.Mockito;
                import org.springframework.boot.test.mock.mockito.MockBean;
                import org.springframework.test.context.bean.override.mockito.MockitoBean;
                import org.springframework.beans.factory.annotation.Autowired;
                import static org.mockito.Mockito.*;
                class Mocks {
                  @Mock Service field;
                  @MockBean Service bean;
                  @MockitoBean Service override;
                  @InjectMocks Service injected;
                  @Autowired Service spring;
                  @Test void mix() {
                    new Service().work();
                    new Service().work();
                    field.work();
                    bean.work();
                    override.work();
                    injected.work();
                    spring.work();
                    Service direct = Mockito.mock(Service.class); direct.work();
                    Service alias = direct; alias.work();
                    Service assigned; assigned = mock(Service.class); assigned.work();
                    when(new Service().work()); verify(new Service()).work();
                    helper(field); helper(new Service());
                  }
                  void helper(Service argument) { Service alias = argument; alias.work(); }
                  @Test void injectedOnly() { injected.other(); spring.other(); }
                  @Test void shadow() { Service field = new Service(); field.other(); }
                  @Test void fieldOnly() { field.other(); }
                  @Test void beanOnly() { bean.other(); }
                  @Test void overrideOnly() { override.other(); }
                  @Test void localOnly() { Service local = Mockito.mock(Service.class); local.other(); }
                  @Test void assignmentOnly() { Service local; local = mock(Service.class); local.other(); }
                  @Test void helperOnly() { helper(field); }
                  @Test void parameterOnly(@Mock Service argument) { argument.other(); }
                  @Test void whenOnly() { when(new Service().other()); }
                  @Test void verifyOnly() { verify(new Service()).other(); }
                }
                """);
        JsonNode doc = analyze(root);
        JsonNode real = exercise(doc, "Mocks#mix", "work", false), mocked = exercise(doc, "Mocks#mix", "work", true);
        assertTrue(real.path("evidences").size() >= 4, real.toString());
        assertTrue(mocked.path("evidences").size() >= 8, mocked.toString());
        assertEquals("mocked", keys(real).get(keys(real).size() - 1)); assertEquals("mocked", keys(mocked).get(keys(mocked).size() - 1));
        exercise(doc, "Mocks#injectedOnly", "other", false); exercise(doc, "Mocks#shadow", "other", false);
        for (String name : List.of("fieldOnly", "beanOnly", "overrideOnly", "localOnly", "assignmentOnly", "parameterOnly", "whenOnly", "verifyOnly"))
            exercise(doc, "Mocks#" + name, "other", true);
        exercise(doc, "Mocks#helperOnly", "work", true);
        assertEquals(13, edges(doc, "exercises").size(), "Same test->target keeps both mocked states; injected and shadowed fields stay real");
        assertFalse(ids(doc).stream().anyMatch(id -> id.startsWith("java:org.mockito.")));
    }

    @Test void foreignIdentitiesDynamicAnnotationsAndUnknownCallsNeverCreateGuessedTestsOrMocks() throws Exception {
        Path root = fixture();
        put(root, TESTS + "/foreign/FalseFriends.java", """
                package foreign;
                import org.junit.jupiter.api.Test;
                import org.junit.jupiter.api.TestFactory;
                @interface Mock {}
                @interface RepeatedTest { int value(); }
                @interface ComposedTest {}
                class Mockito {
                  static <T> T mock(Class<T> type) { return null; }
                  static <T> T verify(T value) { return value; }
                  static <T> T when(T value) { return value; }
                }
                class FalseFriends {
                  @Mock demo.Service field;
                  @Test void known() {
                    field.work();
                    demo.Service value = Mockito.mock(demo.Service.class); value.work();
                    Mockito.when(new demo.Service().work());
                    Mockito.verify(new demo.Service()).work();
                    missing.work();
                  }
                  @TestFactory void dynamic() { new demo.Service().other(); }
                  @RepeatedTest(2) void fake() { new demo.Service().other(); }
                  @ComposedTest void composed() { new demo.Service().other(); }
                  void ordinary() { new demo.Service().other(); }
                }
                """);
        put(root, TESTS + "/shadow/Shadow.java", """
                package shadow;
                import org.junit.jupiter.api.Test;
                import org.mockito.Mockito;
                class Shadow {
                  MissingFactory Mockito;
                  @Test void valueNotType() { Mockito.when(new demo.Service().work()); }
                }
                """);
        JsonNode doc = analyze(root);
        assertEquals(Set.of("test:foreign.FalseFriends#known", "test:shadow.Shadow#valueNotType"), ids(doc).stream().filter(id -> id.startsWith("test:")).collect(java.util.stream.Collectors.toSet()));
        assertEquals(2, edges(doc, "exercises").size());
        assertTrue(edges(doc, "exercises").stream().noneMatch(e -> e.path("mocked").asBoolean()));
        assertEquals("java:demo.Service#work()", edges(doc, "exercises").get(0).path("to").asText());
        assertTrue(codes(doc).contains("CALL_UNRESOLVED"));
        assertTrue(codes(doc).contains("TEST_ANNOTATION_UNRESOLVED"));
    }

    @Test void setupFieldAssignmentsAndInOrderVerificationArePositiveMockOriginsNotLifecycleExecution() throws Exception {
        Path root = fixture();
        put(root, TESTS + "/org/mockito/Mockito.java", "package org.mockito; public class Mockito { public static <T> T mock(Class<T> type) { return null; } }");
        put(root, TESTS + "/org/mockito/InOrder.java", "package org.mockito; public interface InOrder { <T> T verify(T mock); }");
        put(root, TESTS + "/demo/Setup.java", """
                package demo;
                import org.junit.jupiter.api.Test;
                import org.mockito.Mockito;
                import org.mockito.InOrder;
                class Setup {
                  Service service;
                  InOrder order;
                  @org.junit.jupiter.api.BeforeEach void setup() { this.service = Mockito.mock(Service.class); }
                  @Test void fieldAssignedInSetup() { service.work(); }
                  @Test void inOrder() { order.verify(new Service()).other(); }
                  @Test void shadow() { Service service = new Service(); service.work(); }
                }
                """);
        JsonNode doc = analyze(root);
        exercise(doc, "Setup#fieldAssignedInSetup", "work", true);
        exercise(doc, "Setup#inOrder", "other", true);
        exercise(doc, "Setup#shadow", "work", false);
        assertEquals(3, edges(doc, "exercises").size());
        assertFalse(ids(doc).stream().anyMatch(id -> id.contains("#setup(")), "Lifecycle methods are not invoked or turned into graph roots");
    }

    @Test void narrowMultipleRootsResolveOnlyAuthorizedAstsAndNormalizeMetadata() throws Exception {
        Path root = fixture();
        put(root, "lombok.config", "config.stopBubbling = true\n");
        put(root, TESTS + "/allowed/Tests.java", """
                package allowed; import org.junit.jupiter.api.Test;
                class Tests { @Test void linked() { support.Helper.run(); secret.Secret.run(); } }
                """);
        put(root, TESTS + "/support/Helper.java", "package support; public class Helper { public static void run() { new demo.Service().work(); } }");
        put(root, TESTS + "/secret/Secret.java", "package secret; public class Secret { public static void run() { new demo.Service().other(); } }");
        put(root, TESTS + "/secret/Broken.java", "this is deliberately not Java");
        List<String> roots = List.of(TESTS + "/support", TESTS + "/allowed/.", TESTS + "/allowed");
        JsonNode doc = JSON.valueToTree(result(root, roots).document());
        assertEquals(JSON.valueToTree(List.of(TESTS + "/allowed", TESTS + "/support")), doc.path("source").path("testRoots"));
        assertEquals(1, edges(doc, "exercises").size());
        assertEquals("java:demo.Service#work()", edges(doc, "exercises").get(0).path("to").asText());
        assertEquals("src/test/java/support/Helper.java", edges(doc, "exercises").get(0).path("evidence").path("file").asText());
        assertFalse(codes(doc).contains("JAVA_PARSE_ERROR"), "Unauthorized sibling Java is never parsed");
        assertTrue(codes(doc).contains("CALL_UNRESOLVED"));
        assertFalse(doc.toString().contains("secret/"));
        assertTrue(keys(doc.path("source")).indexOf("sourceRoots") < keys(doc.path("source")).indexOf("testRoots"));
        assertTrue(keys(doc.path("source")).indexOf("testRoots") < keys(doc.path("source")).indexOf("lombokConfigs"));
        assertArrayEquals(IndexDocument.bytes(result(root, roots).document()), IndexDocument.bytes(result(root, List.of(TESTS + "/allowed", TESTS + "/support")).document()));
    }

    @Test void inheritedDeclarationsKeepBaseIdentityAndOverloadedTestIdsAreRejected() throws Exception {
        Path root = fixture();
        put(root, TESTS + "/demo/Base.java", """
                package demo; import org.junit.jupiter.api.Test;
                abstract class Base {
                  @Test void inherited() { helper(); }
                  protected void helper() { new Service().work(); }
                }
                class Child extends Base { @Test void own() { helper(); } }
                class OtherChild extends Base { }
                class Collision {
                  @Test void overloaded() { new Service().work(); }
                  @org.junit.jupiter.params.ParameterizedTest void overloaded(int value) { new Service().other(); }
                }
                """);
        JsonNode doc = analyze(root);
        assertEquals(Set.of("test:demo.Base#inherited", "test:demo.Child#own"), ids(doc).stream().filter(id -> id.startsWith("test:")).collect(java.util.stream.Collectors.toSet()));
        exercise(doc, "Base#inherited", "work", false); exercise(doc, "Child#own", "work", false);
        assertTrue(codes(doc).containsAll(Set.of("TEST_ID_COLLISION", "TEST_INHERITANCE_DECLARATION_ONLY")));
        assertEquals(2, edges(doc, "exercises").size());
    }

    @Test void noTestRootsIsExactlyUnchangedAndEnrichmentPreservesEveryProductionRecord() throws Exception {
        Path root = fixture();
        put(root, "src/main/java/demo/Controller.java", """
                package demo;
                @org.springframework.web.bind.annotation.RestController
                class Controller {
                  @org.springframework.web.bind.annotation.GetMapping("/work")
                  public String entry() { return new Service().work(); }
                }
                """);
        put(root, "src/main/java/demo/Api.java", "package demo; public interface Api { String run(); }");
        put(root, "src/main/java/demo/Impl.java", "package demo; public class Impl implements Api { public String run() { return new Service().work(); } }");
        put(root, TESTS + "/demo/Tests.java", """
                package demo; import org.junit.jupiter.api.Test;
                class Tests implements Api {
                  public String run() { return "must not become a production implementation"; }
                  @Test void linked() { ((Api) new Impl()).run(); }
                }
                """);
        put(root, TESTS + "/demo/Service.java", "package demo; class Service { @org.junit.jupiter.api.Test void conflict() {} }");
        Map<String, Object> input = JavaHttpAnalyzer.analyze(root, SOURCES, "fixture", "0".repeat(40));
        var old = CallChainAnalyzer.analyze(root, SOURCES, List.of(), input, FrameworkRules.none());
        var disabled = CallChainAnalyzer.analyze(root, SOURCES, List.of(), input, FrameworkRules.none(), List.of());
        assertArrayEquals(IndexDocument.bytes(old.document()), IndexDocument.bytes(disabled.document()));
        assertEquals(old.metrics(), disabled.metrics());
        JsonNode baseline = JSON.valueToTree(old.document()), enabled = analyze(root);
        for (String key : List.of("nodes", "edges")) for (JsonNode previous : baseline.path(key))
            assertTrue(java.util.stream.StreamSupport.stream(enabled.path(key).spliterator(), false).anyMatch(previous::equals), "Production record changed: " + previous);
        assertTrue(codes(enabled).contains("SOURCE_TYPE_COLLISION"));
        assertFalse(ids(enabled).contains("test:demo.Service#conflict"));
        assertEquals(1, edges(enabled, "implemented_by").size());
        assertEquals("certain", edges(enabled, "implemented_by").get(0).path("certainty").asText());
        assertFalse(edges(enabled, "implemented_by").get(0).path("to").asText().startsWith("java:demo.Tests#"));
        assertFalse(JSON.valueToTree(disabled.document()).path("source").has("testRoots"));
    }

    @Test void duplicateAuthorizedTestTypesAreRejectedAndEmptyAuthorizationIsStillExplicit() throws Exception {
        Path root = fixture();
        Files.createDirectories(root.resolve(TESTS + "/empty"));
        JsonNode empty = JSON.valueToTree(result(root, List.of(TESTS + "/empty")).document());
        assertEquals(JSON.valueToTree(List.of(TESTS + "/empty")), empty.path("source").path("testRoots"));
        assertEquals(0, empty.path("nodes").size()); assertEquals(0, empty.path("edges").size());
        for (String name : List.of("one", "two")) put(root, TESTS + "/" + name + "/Same.java",
                "package demo; class Same { @org.junit.jupiter.api.Test void test() { new Service().work(); } }");
        JsonNode collision = analyze(root);
        assertTrue(codes(collision).contains("SOURCE_TYPE_COLLISION"));
        assertEquals(0, collision.path("nodes").size()); assertEquals(0, collision.path("edges").size());
    }

    @Test void invalidRootsAndAllSymbolicLinksAreRejectedWithoutReadingTargets() throws Exception {
        Path root = fixture(); Files.createDirectories(root.resolve(TESTS));
        for (String invalid : List.of("", ".", "../src/test/java", "/src/test/java", "src/main/java", "target/src/test/java",
                "src/test/java/../java", "src/test/java/target", "src/test/java/classes", "src/test/java/.git", "src/test/java/missing", "C:/src/test/java", "src\\test\\java"))
            assertThrows(IOException.class, () -> result(root, List.of(invalid)), invalid);
        Path outside = root.resolve("outside"); Files.createDirectories(outside);
        Files.writeString(outside.resolve("Broken.java"), "never read me");
        Files.createSymbolicLink(root.resolve(TESTS + "/linked"), outside);
        assertThrows(IOException.class, () -> result(root, List.of(TESTS + "/linked")));
        assertThrows(IOException.class, () -> result(root, List.of(TESTS)));
        Files.createDirectories(root.resolve(TESTS + "/files"));
        Files.createSymbolicLink(root.resolve(TESTS + "/files/A.java"), outside.resolve("Broken.java"));
        assertThrows(IOException.class, () -> result(root, List.of(TESTS + "/files")));
        assertThrows(IOException.class, () -> CallChainAnalyzer.analyze(root, List.of(), List.of(), Map.of(), FrameworkRules.none(), List.of(TESTS)));
    }
}
