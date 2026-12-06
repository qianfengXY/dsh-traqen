package io.traqen.javaindex;

import com.fasterxml.jackson.databind.*;
import com.networknt.schema.*;
import java.nio.file.*;
import java.util.*;
import org.junit.jupiter.api.Test;
import static org.junit.jupiter.api.Assertions.*;

/** Fixture Java is parsed as data only; no Spring/JUnit/corpus code is compiled or run. */
class HttpTestLinkageTest {
    private static final ObjectMapper JSON = new ObjectMapper();
    private static final String MAIN = "src/main/java", TEST = "src/test/java";
    private Path fixture(String tests, String controllers) throws Exception {
        Path base = Path.of("target/tmp").toAbsolutePath(); Files.createDirectories(base);
        Path root = Files.createTempDirectory(base, "http-test-links-");
        put(root, MAIN + "/demo/Controller.java", """
                package demo;
                import org.springframework.web.bind.annotation.*;
                @RestController class Controller {
                  @GetMapping("/owners/{id}") String show(int id) { return downstream(); }
                  @GetMapping("/owners/new") String form() { return "form"; }
                  @PostMapping("/owners/new") String save() { return downstream(); }
                  @GetMapping("/owners") String list() { return "list"; }
                  String downstream() { return "never executed"; }
                """ + controllers + "\n}");
        put(root, TEST + "/demo/Tests.java", """
                package demo;
                import org.junit.jupiter.api.Test;
                import org.springframework.test.web.servlet.MockMvc;
                import org.springframework.test.web.servlet.request.MockMvcRequestBuilders;
                import org.springframework.test.web.reactive.server.WebTestClient;
                import org.springframework.http.HttpMethod;
                import static org.springframework.test.web.servlet.request.MockMvcRequestBuilders.*;
                class Tests {
                  MockMvc mvc;
                  WebTestClient web;
                  static final int ID = 1;
                  static final String CREATE = "/owners/" + "new";
                """ + tests + "\n}");
        return root;
    }
    private static void put(Path root, String file, String text) throws Exception {
        Path p = root.resolve(file); Files.createDirectories(p.getParent()); Files.writeString(p, text);
    }
    private static CallChainAnalyzer.AnalysisResult result(Path root) throws Exception {
        return CallChainAnalyzer.analyze(root, List.of(MAIN), List.of(),
                JavaHttpAnalyzer.analyze(root, List.of(MAIN), "https://example.invalid/synthetic.git", "0".repeat(40)),
                FrameworkRules.none(), List.of(TEST), List.of(), false, true, false);
    }
    private static JsonNode doc(Path root) throws Exception { return JSON.valueToTree(result(root).document()); }
    private static List<JsonNode> requests(JsonNode doc) {
        List<JsonNode> out = new ArrayList<>(); doc.path("edges").forEach(e -> { if (e.has("requestSources")) out.add(e); }); return out;
    }
    private static JsonNode link(JsonNode doc, String test, String handler) {
        return requests(doc).stream().filter(e -> e.path("from").asText().equals("test:demo.Tests#" + test)
                && e.path("to").asText().startsWith("java:demo.Controller#" + handler + "("))
                .findFirst().orElseThrow(() -> new AssertionError("Missing " + test + " -> " + handler + "\n" + doc));
    }
    private static Set<String> codes(JsonNode doc) {
        Set<String> out = new HashSet<>(); doc.path("diagnostics").forEach(d -> out.add(d.path("code").asText())); return out;
    }
    private static void valid(JsonNode doc) throws Exception {
        var schema = JsonSchemaFactory.getInstance(SpecVersion.VersionFlag.V202012).getSchema(JSON.readTree(Files.readAllBytes(Path.of("../contract/traqen-index.schema.json"))));
        assertEquals(Set.of(), schema.validate(doc));
        Set<String> ids = new HashSet<>(); doc.path("nodes").forEach(n -> ids.add(n.path("id").asText()));
        for (var edge : doc.path("edges")) { assertTrue(ids.contains(edge.path("from").asText())); assertTrue(ids.contains(edge.path("to").asText())); }
    }
    @Test void mockMvcLiteralTemplateAndStaticMethodFormsSelectDirectHandlers() throws Exception {
        Path root = fixture("""
                  @Test void create() { mvc.perform(post(CREATE).param("name", "Jane")); }
                  @Test void read() { mvc.perform(get("/owners/{id}", ID)); }
                  @Test void literalWins() { mvc.perform(get("/owners/new")); }
                  @Test void qualified() { this.mvc.perform(MockMvcRequestBuilders.post("/owners/new")); }
                  @Test void generic() { mvc.perform(request(HttpMethod.POST, "/owners/new")); }
                  @Test void query() { mvc.perform(get("/owners?page=1").param("name", unknown())); }
                """, "");
        var d = doc(root); assertEquals(6, requests(d).size());
        link(d, "create", "save"); link(d, "literalWins", "form"); link(d, "qualified", "save"); link(d, "generic", "save"); link(d, "query", "list");
        var read = link(d, "read", "show"); assertFalse(read.path("mocked").asBoolean());
        assertEquals("/owners/1", read.path("requestSources").get(0).path("path").asText());
        assertEquals("/owners/{id}", read.path("requestSources").get(0).path("template").asText());
        assertEquals("http:GET /owners/{id}", read.path("requestSources").get(0).path("entrypoint").asText());
        assertTrue(requests(d).stream().allMatch(e -> !e.path("to").asText().contains("downstream")));
        assertEquals("MockMvc", read.path("requestSources").get(0).path("framework").asText()); valid(d);
        assertArrayEquals(IndexDocument.bytes(result(root).document()), IndexDocument.bytes(result(root).document()));
    }
    @Test void webTestClientFluentLiteralAndDynamicLambdaAreConservative() throws Exception {
        var d = doc(fixture("""
                  @Test void webRead() { web.get().uri("/owners/{id}", 2).exchange().expectStatus().isOk(); }
                  @Test void webWrite() { web.method(HttpMethod.POST).uri(CREATE).bodyValue("ignored").exchange(); }
                  @Test void lambda() { web.get().uri(b -> b.path("/owners/new").build()).exchange(); }
                  @Test void unknown() { web.get().uri(path()).exchange(); }
                """, ""));
        assertEquals(2, requests(d).size());
        assertEquals("WebTestClient", link(d, "webRead", "show").path("requestSources").get(0).path("framework").asText());
        link(d, "webWrite", "save"); assertTrue(codes(d).contains("HTTP_TEST_REQUEST_DYNAMIC")); valid(d);
    }
    @Test void dynamicRequestsUnknownEndpointsAndAmbiguityNeverInventCoverage() throws Exception {
        var d = doc(fixture("""
                  @Test void dynamic(String path) { mvc.perform(get(path)); }
                  @Test void variable(int id) { mvc.perform(get("/owners/{id}", id)); }
                  @Test void missing() { mvc.perform(get("/absent")); }
                  @Test void ambiguous() { mvc.perform(get("/ambiguous")); }
                  @Test void unknownBuilder() { mvc.perform(makeRequest()); }
                  @Test void shadow(String CREATE) { mvc.perform(post(CREATE)); }
                """, """
                  @GetMapping("/ambiguous") String a() { return "a"; }
                  @GetMapping("/ambiguous") String b() { return "b"; }
                """));
        assertTrue(requests(d).isEmpty());
        assertTrue(codes(d).containsAll(Set.of("HTTP_TEST_REQUEST_DYNAMIC", "HTTP_TEST_HANDLER_UNRESOLVED", "HTTP_TEST_HANDLER_AMBIGUOUS"))); valid(d);
    }
    @Test void sharedHelpersAreBoundedAndRepeatedRequestsAggregateEvidence() throws Exception {
        var d = doc(fixture("""
                  @Test void helpers() { helper(); }
                  void helper() { helper();
                    mvc.perform(post("/owners/new"));
                    mvc.perform(post(CREATE));
                  }
                  @Test void helperAgain() { helper(); }
                  void uncalled() { mvc.perform(get("/owners/new")); }
                """, ""));
        assertEquals(2, requests(d).size());
        var e = link(d, "helpers", "save"); assertEquals(2, e.path("requestSources").size());
        assertEquals(2, e.path("evidences").size()); link(d, "helperAgain", "save"); valid(d);
    }
    @Test void unrelatedSameNamedReceiversAndBuilderMethodsAreNotFrameworkRequests() throws Exception {
        Path root = fixture("""
                  @Test void unrelated(Fake mvc) { mvc.perform(get("/owners/new")); }
                  static class Fake { void perform(Object request) {} }
                  @Test void localBuilder() { mvc.perform(post("/owners/new")); }
                  Object post(String path) { return null; }
                """, "");
        var d = doc(root); assertTrue(requests(d).isEmpty());
        assertTrue(codes(d).contains("HTTP_TEST_REQUEST_DYNAMIC")); valid(d);
    }
    @Test void builderAndHttpMethodValuesCannotImpersonateImportedTypes() throws Exception {
        var d = doc(fixture("""
                  static class FakeBuilders { Object post(String path) { return null; } }
                  @Test void builderShadow() {
                    FakeBuilders MockMvcRequestBuilders = new FakeBuilders();
                    mvc.perform(MockMvcRequestBuilders.post("/owners/new"));
                  }
                  static class FakeMethod { HttpMethod GET = HttpMethod.POST; }
                  @Test void methodShadow() {
                    FakeMethod HttpMethod = new FakeMethod();
                    mvc.perform(request(HttpMethod.GET, "/owners/new"));
                  }
                  @Test void hugeLiteral() { mvc.perform(get("/owners/{id}", 999999999999999999999999999L)); }
                """, ""));
        assertTrue(requests(d).isEmpty()); assertTrue(codes(d).contains("HTTP_TEST_REQUEST_DYNAMIC")); valid(d);
    }
    @Test void uncertainMappingAndLiteralTemplateCollisionNeverChooseAnotherHandler() throws Exception {
        var d = doc(fixture("""
                  @Test void conditional() { mvc.perform(get("/owners/special")); }
                  @Test void expandedLiteral() { mvc.perform(get("/owners/{id}", "new")); }
                """, """
                  @GetMapping(value="/owners/special", params="mode=active") String special() { return "special"; }
                """));
        assertEquals(1, requests(d).size()); link(d, "expandedLiteral", "form");
        assertTrue(codes(d).contains("HTTP_TEST_HANDLER_AMBIGUOUS")); valid(d);
    }
    @Test void unsupportedRoutesCannotBeDiscardedToInventAUniqueMatch() throws Exception {
        var d = doc(fixture("@Test void regex() { mvc.perform(get(\"/owners/1\")); }", """
                  @GetMapping("/owners/{id:[0-9]+}") String numeric() { return "numeric"; }
                """));
        assertTrue(requests(d).isEmpty()); assertTrue(codes(d).contains("HTTP_TEST_HANDLER_AMBIGUOUS")); valid(d);
    }
    @Test void samePackageReceiverTypeWinsOverFrameworkWildcardImport() throws Exception {
        Path root = fixture("@Test void falseReceiver() { mvc.perform(get(CREATE)); }", "");
        put(root, TEST + "/demo/Tests.java", """
                package demo;
                import org.junit.jupiter.api.Test;
                import org.springframework.test.web.servlet.*;
                import static org.springframework.test.web.servlet.request.MockMvcRequestBuilders.*;
                class Tests { MockMvc mvc; @Test void fake() { mvc.perform(get("/owners/new")); } }
                """);
        put(root, TEST + "/demo/MockMvc.java", "package demo; class MockMvc { void perform(Object request) {} }");
        assertTrue(requests(doc(root)).isEmpty());
    }
    @Test void mockedRepositoryDoesNotMarkTheSourceHandlerMocked() throws Exception {
        var d = doc(fixture("""
                  @org.springframework.test.context.bean.override.mockito.MockitoBean Object repository;
                  @Test void controller() { mvc.perform(post(CREATE)); }
                """, ""));
        assertEquals(1, requests(d).size()); assertFalse(link(d, "controller", "save").path("mocked").asBoolean()); valid(d);
    }
    @Test void declarationOnlyTestRootsRemainTheAuthorizationBoundary() throws Exception {
        Path root = fixture("@Test void yes() { mvc.perform(post(CREATE)); }", "");
        put(root, "hidden/Hidden.java", "package demo; class Hidden { @org.junit.jupiter.api.Test void no() { mvc.perform(post(\"/owners/new\")); } }");
        var d = doc(root); assertEquals(1, requests(d).size());
        var noTests = CallChainAnalyzer.analyze(root, List.of(MAIN), List.of(), JavaHttpAnalyzer.analyze(root, List.of(MAIN), "https://example.invalid/a.git", "0".repeat(40)), FrameworkRules.none());
        assertTrue(requests(JSON.valueToTree(noTests.document())).isEmpty()); valid(d);
    }
}
