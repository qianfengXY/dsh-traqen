package io.traqen.javaindex;

import com.fasterxml.jackson.databind.*;
import com.fasterxml.jackson.databind.node.*;
import com.github.javaparser.StaticJavaParser;
import com.networknt.schema.*;
import java.nio.file.*;
import java.util.*;
import org.junit.jupiter.api.*;
import org.junit.jupiter.api.io.TempDir;
import static org.junit.jupiter.api.Assertions.*;

/** These sources are parser input only: no fixture code or annotations are compiled or executed. */
class ApiDocExtractorTest {
    private static final ObjectMapper JSON = new ObjectMapper();
    private static final String ROOT = "module/src/main/java";
    @TempDir Path root;

    private void source(String name, String text) throws Exception {
        Path file = root.resolve(ROOT + "/demo/" + name + ".java");
        Files.createDirectories(file.getParent());
        Files.writeString(file, text);
    }
    private Map<String, Object> analyze() throws Exception {
        return JavaHttpAnalyzer.analyze(root, List.of(ROOT), "https://example.invalid/api.git", "0".repeat(40));
    }
    private JsonNode doc(Map<String, Object> index, String path) {
        for (JsonNode node : JSON.valueToTree(index).path("nodes"))
            if (node.path("path").asText().equals(path)) return node.path("apiDoc");
        throw new AssertionError(path);
    }
    private static JsonNode named(JsonNode array, String name) {
        for (JsonNode node : array) if (node.path("name").asText().equals(name)) return node;
        throw new AssertionError("Missing field " + name + " in " + array);
    }
    private static List<String> names(JsonNode array) {
        List<String> result = new ArrayList<>();
        array.forEach(n -> result.add(n.path("name").asText()));
        return result;
    }
    @BeforeEach void fixture() throws Exception {
        source("Api", """
                package demo;
                import org.springframework.web.bind.annotation.*;
                import org.springframework.security.access.prepost.PreAuthorize;
                import io.swagger.v3.oas.annotations.*;
                import io.swagger.v3.oas.annotations.tags.Tag;
                import io.swagger.v3.oas.annotations.media.Schema;
                import javax.annotation.security.PermitAll;
                import javax.validation.constraints.*;
                import java.util.List;
                import java.util.Map;
                import javax.servlet.http.HttpServletRequest;
                @Tag(name = "测试接口")
                @RestController
                class Api {
                    @Operation(summary = "创建对象", description = "纯语法文档")
                    @PreAuthorize("@ss.hasPermission('write') or @ss.hasPermission('read') or @ss.hasPermission('write')")
                    @PostMapping("/create/{id}")
                    @Parameters({@Parameter(name = "id", description = "路径编号", example = "7"),
                        @Parameter(name = "q", description = "搜索词", required = false)})
                    CommonResult<PageResult<ItemVO>> create(@PathVariable("id") Long id,
                        @RequestParam(name = "q", required = false) String query,
                        @Parameter(description = "请求令牌", example = "abc") @RequestHeader("Token") String token,
                        @RequestBody BodyVO body, QueryVO queryObject, HttpServletRequest servlet) { return null; }
                    @GetMapping("/list")
                    @PermitAll
                    CommonResult<List<ItemVO>> list() { return null; }
                    @GetMapping("/boolean")
                    CommonResult<Boolean> booleanResult() { return null; }
                    @GetMapping("/missing")
                    MissingVO missing() { return null; }
                    @GetMapping("/headers")
                    @Parameter(name = "headers", description = "透传请求头")
                    void headers(@RequestHeader Map<String, String> headers,
                        @RequestParam(defaultValue = "20") Integer limit) {}
                    @GetMapping("/only-query")
                    Long queryOnly(@RequestParam("id") Long id) { return null; }
                    @GetMapping("/only-path/{id}")
                    Long pathOnly(@PathVariable("id") Long id) { return null; }
                    @GetMapping("/only-header")
                    Long headerOnly(@RequestHeader("X-Token") String token) { return null; }
                    @PostMapping("/only-body")
                    Long bodyOnly(@RequestBody BodyVO body) { return null; }
                    @Operation(summary = TITLE)
                    @GetMapping("/symbolic")
                    void symbolic() {}
                }
                class PageParam {
                    static final int PAGE_SIZE = 20;
                    @Schema(description = "页码", requiredMode = Schema.RequiredMode.REQUIRED, example = "1")
                    Integer pageNo;
                    @NotNull @Schema(description = "每页条数", required = false)
                    Integer pageSize;
                }
                class QueryVO extends PageParam {
                    @Schema(description = "名称") String name;
                }
                class Base<T> {
                    @Schema(description = "父类字段") T inherited;
                    @Schema(description = "将被覆盖") String overridden;
                }
                class BodyVO extends Base<DetailVO> {
                    @NotBlank @Schema(description = "正文", example = "hello") String title;
                    @Schema(required = false) Long optional;
                    DetailVO detail;
                    List<DetailVO> details;
                    BodyVO self;
                    MissingVO missing;
                    @Schema(description = "子类字段") Long overridden;
                    static String ignored;
                }
                class ItemVO {
                    @Schema(description = "编号", required = true) Long id;
                    DetailVO nested;
                    ItemVO parent;
                }
                class DetailVO { LeafVO leaf; }
                class LeafVO { DeepVO deep; }
                class DeepVO { String value; }
                """);
    }

    @Test void operationTagPermissionsAndAllParameterSources() throws Exception {
        JsonNode api = doc(analyze(), "/create/{id}");
        assertEquals("创建对象", api.path("summary").asText(), api.toPrettyString());
        assertEquals("纯语法文档", api.path("description").asText());
        assertEquals("测试接口", api.path("group").asText());
        assertEquals(JSON.readTree("[\"read\",\"write\"]"), api.path("permission"));
        JsonNode parameters = api.path("parameters");
        assertEquals(List.of("id", "q", "Token", "pageNo", "pageSize", "name"), names(parameters));
        JsonNode id = named(parameters, "id");
        assertEquals("path", id.path("in").asText());
        assertTrue(id.path("required").asBoolean());
        assertEquals("路径编号", id.path("description").asText());
        assertEquals("7", id.path("example").asText());
        assertFalse(named(parameters, "q").path("required").asBoolean());
        assertEquals("搜索词", named(parameters, "q").path("description").asText());
        assertEquals("header", named(parameters, "Token").path("in").asText());
        assertEquals("abc", named(parameters, "Token").path("example").asText());
        assertEquals("QueryVO", named(parameters, "pageNo").path("sourceType").asText());
        assertEquals("query", named(parameters, "pageNo").path("in").asText());
        assertTrue(named(parameters, "pageNo").path("required").asBoolean());
        assertTrue(named(parameters, "pageSize").path("required").asBoolean(), "validation takes precedence over Schema false");
        assertEquals("1", named(parameters, "pageNo").path("example").asText());
        assertEquals("BodyVO", api.path("requestBody").path("type").asText());
        JsonNode headers = doc(analyze(), "/headers");
        assertEquals(List.of("headers", "limit"), names(headers.path("parameters")));
        assertEquals("Map<String, String>", named(headers.path("parameters"), "headers").path("type").asText());
        assertFalse(named(headers.path("parameters"), "limit").path("required").asBoolean());
    }

    @Test void springWildcardAnnotationsKeepDistinctIdentities() throws Exception {
        Map<String, Object> index = analyze();
        for (String path : List.of("/only-query", "/only-path/{id}", "/only-header")) {
            JsonNode api = doc(index, path);
            assertFalse(api.has("requestBody"), path);
            assertEquals(1, api.path("parameters").size(), path);
        }
        assertEquals("query", doc(index, "/only-query").path("parameters").get(0).path("in").asText());
        assertEquals("path", doc(index, "/only-path/{id}").path("parameters").get(0).path("in").asText());
        assertEquals("header", doc(index, "/only-header").path("parameters").get(0).path("in").asText());
        assertEquals("X-Token", doc(index, "/only-header").path("parameters").get(0).path("name").asText());
        assertEquals("BodyVO", doc(index, "/only-body").path("requestBody").path("type").asText());
        assertFalse(doc(index, "/only-body").has("parameters"));
    }

    @Test void bodyIncludesInheritedGenericFieldsNestedContainersCyclesAndDepthLimit() throws Exception {
        JsonNode api = doc(analyze(), "/create/{id}");
        JsonNode fields = api.path("requestBody").path("fields");
        assertEquals(List.of("inherited", "overridden", "title", "optional", "detail", "details", "self", "missing"), names(fields));
        assertEquals("DetailVO", named(fields, "inherited").path("type").asText());
        assertEquals("Long", named(fields, "overridden").path("type").asText());
        assertEquals("子类字段", named(fields, "overridden").path("description").asText());
        assertTrue(named(fields, "title").path("required").asBoolean());
        assertEquals("hello", named(fields, "title").path("example").asText());
        assertFalse(named(fields, "optional").path("required").asBoolean());
        assertTrue(named(fields, "self").path("truncated").asBoolean());
        assertFalse(named(fields, "self").has("children"));
        JsonNode leaf = named(named(fields, "details").path("children"), "leaf");
        assertTrue(named(leaf.path("children"), "deep").path("truncated").asBoolean());
        assertFalse(named(leaf.path("children"), "deep").has("children"));
        assertEquals(JSON.readTree("[\"MissingVO\"]"), api.path("unresolved"));
    }

    @Test void responsePeelsPageListAndScalarWithoutInventingWrapperFields() throws Exception {
        Map<String, Object> index = analyze();
        JsonNode page = doc(index, "/create/{id}").path("response");
        assertEquals("CommonResult<PageResult<ItemVO>>", page.path("type").asText());
        assertEquals("ItemVO", page.path("dataType").asText());
        assertEquals(JSON.readTree("[\"CommonResult\",\"PageResult\"]"), page.path("container"));
        assertEquals(List.of("id", "nested", "parent"), names(page.path("fields")));
        assertTrue(named(page.path("fields"), "parent").path("truncated").asBoolean());
        JsonNode list = doc(index, "/list");
        assertTrue(list.path("permitAll").asBoolean());
        assertFalse(list.has("summary"));
        assertEquals(JSON.readTree("[\"CommonResult\",\"List\"]"), list.path("response").path("container"));
        JsonNode scalar = doc(index, "/boolean");
        assertEquals("Boolean", scalar.path("response").path("dataType").asText());
        assertTrue(scalar.path("response").path("fields").isEmpty());
        assertFalse(scalar.has("unresolved"));
        assertEquals(JSON.readTree("[\"MissingVO\"]"), doc(index, "/missing").path("unresolved"));
        assertFalse(doc(index, "/symbolic").has("summary"), "do not evaluate constants or guess");
    }

    @Test void autoAndUnknownSchemaRequiredModesDoNotUnboxNullOrInventRequiredness() throws Exception {
        source("AutoApi", """
                package demo;
                import org.springframework.web.bind.annotation.*;
                import io.swagger.v3.oas.annotations.media.Schema;
                import static io.swagger.v3.oas.annotations.media.Schema.RequiredMode.AUTO;
                @RestController class AutoApi {
                    @PostMapping("/auto-mode") void accept(@RequestBody AutoBody body) {}
                }
                class AutoBody {
                    @Schema(requiredMode = Schema.RequiredMode.AUTO) String automatic;
                    @Schema(requiredMode = AUTO) String importedAutomatic;
                    @Schema(requiredMode = Schema.RequiredMode.UNKNOWN) String unsupported;
                    @Schema(required = false, requiredMode = Schema.RequiredMode.AUTO) String explicit;
                    @Schema(requiredMode = Schema.RequiredMode.REQUIRED) String required;
                    @Schema(requiredMode = Schema.RequiredMode.NOT_REQUIRED) String optional;
                }
                """);
        JsonNode fields = doc(analyze(), "/auto-mode").path("requestBody").path("fields");
        for (String name : List.of("automatic", "importedAutomatic", "unsupported"))
            assertFalse(named(fields, name).has("required"), "unproven requiredness for " + name);
        assertFalse(named(fields, "explicit").path("required").asBoolean());
        assertTrue(named(fields, "required").path("required").asBoolean());
        assertFalse(named(fields, "optional").path("required").asBoolean());
    }

    @Test void evidenceHasSourceAnnotationsSignaturesAndFieldsAndIsSortedDeterministic() throws Exception {
        Map<String, Object> first = analyze();
        assertArrayEquals(IndexDocument.bytes(first), IndexDocument.bytes(analyze()));
        var schema = JsonSchemaFactory.getInstance(SpecVersion.VersionFlag.V202012)
                .getSchema(JSON.readTree(Files.readAllBytes(Path.of("../contract/traqen-index.schema.json"))));
        assertEquals(Set.of(), schema.validate(JSON.valueToTree(first)));
        String text = Files.readString(root.resolve(ROOT + "/demo/Api.java"));
        List<String> lines = text.lines().toList();
        List<String> fragments = new ArrayList<>();
        String previous = "";
        for (JsonNode evidence : doc(first, "/create/{id}").path("evidence")) {
            assertEquals(ROOT + "/demo/Api.java", evidence.path("file").asText());
            int start = evidence.path("startLine").asInt(), end = evidence.path("endLine").asInt();
            assertTrue(start >= 1 && end >= start && end <= lines.size());
            String key = String.format(Locale.ROOT, "%010d:%010d", start, end);
            assertTrue(previous.compareTo(key) < 0, "sorted unique evidence");
            previous = key;
            fragments.add(String.join("\n", lines.subList(start - 1, end)));
        }
        assertTrue(fragments.stream().anyMatch(s -> s.contains("@Operation(summary")));
        assertTrue(fragments.stream().anyMatch(s -> s.contains("CommonResult<PageResult<ItemVO>> create(")));
        assertTrue(fragments.stream().anyMatch(s -> s.contains("Integer pageNo;")));
        assertTrue(fragments.stream().anyMatch(s -> s.contains("String title;")));
        // Strict contract: job nodes cannot acquire apiDoc, and unknown document keys are rejected.
        ObjectNode invalid = JSON.valueToTree(first);
        for (JsonNode node : invalid.path("nodes")) if (node.has("apiDoc")) {
            ((ObjectNode) node.path("apiDoc")).put("invented", true); break;
        }
        assertFalse(schema.validate(invalid).isEmpty());
    }

    @Test void foreignAndShadowedAnnotationsAreNotInterpreted() throws Exception {
        source("Foreign", """
                package demo;
                import org.springframework.web.bind.annotation.*;
                import fake.Operation;
                import fake.Tag;
                import fake.PreAuthorize;
                import fake.PermitAll;
                @Tag(name = "false") @RestController
                class Foreign {
                    @GetMapping("/foreign") @Operation(summary = "false")
                    @PreAuthorize("@ss.hasPermission('false')") @PermitAll
                    String foreign() { return null; }
                }
                """);
        JsonNode api = doc(analyze(), "/foreign");
        assertFalse(api.has("summary")); assertFalse(api.has("group"));
        assertFalse(api.has("permission")); assertFalse(api.has("permitAll"));
    }

    @Test void staticRequiredModesAndAllValidationAnnotationsAreDeterministic() throws Exception {
        source("StaticModes", """
                package demo;
                import org.springframework.web.bind.annotation.*;
                import io.swagger.v3.oas.annotations.media.Schema;
                import static io.swagger.v3.oas.annotations.media.Schema.RequiredMode.REQUIRED;
                import static io.swagger.v3.oas.annotations.media.Schema.RequiredMode.*;
                import javax.validation.constraints.NotEmpty;
                @RestController class StaticModes {
                    @GetMapping("/static-modes") StaticFields get() { return null; }
                }
                class StaticFields {
                    @Schema(requiredMode = REQUIRED) String required;
                    @Schema(requiredMode = NOT_REQUIRED) Long optional;
                    @NotEmpty java.util.List<String> values;
                    @jakarta.validation.constraints.NotNull Long count;
                }
                """);
        JsonNode fields = doc(analyze(), "/static-modes").path("response").path("fields");
        assertTrue(named(fields, "required").path("required").asBoolean());
        assertFalse(named(fields, "optional").path("required").asBoolean());
        assertTrue(named(fields, "values").path("required").asBoolean());
        assertTrue(named(fields, "count").path("required").asBoolean());
    }

    @Test void jobsAreNotDocumentedAndAmbiguousRoutesDoNotPickOneHandler() throws Exception {
        source("Duplicate", """
                package demo;
                import org.springframework.web.bind.annotation.*;
                @RestController class Duplicate {
                    @GetMapping("/duplicate") String first() { return null; }
                    @PostMapping("/different") String another() { return null; }
                    @GetMapping("/duplicate") Long second() { return null; }
                }
                """);
        assertTrue(doc(analyze(), "/duplicate").isMissingNode());
        Map<String, Object> job = IndexDocument.object("id", "job:test", "kind", "entrypoint", "protocol", "job");
        Map<String, Object> index = IndexDocument.object("nodes", List.of(job), "edges", List.of());
        ApiDocExtractor.enrich(index, List.of());
        assertFalse(job.containsKey("apiDoc"));
    }

    @Test void bModeAddsAuthorizedParentSourceWithoutMutatingAInput() throws Exception {
        Path extra = root.resolve("framework/src/main/java/shared/Base.java");
        Files.createDirectories(extra.getParent());
        Files.writeString(extra, "package shared; public class Base { public Long inheritedFromFramework; }");
        source("External", """
                package demo;
                import org.springframework.web.bind.annotation.*;
                import shared.Base;
                @RestController class External {
                    @GetMapping("/external") ExternalVO get() { return null; }
                }
                class ExternalVO extends Base { String own; }
                """);
        Map<String, Object> a = analyze();
        byte[] before = IndexDocument.bytes(a);
        Map<String, Object> b = CallChainAnalyzer.enrich(root, List.of(ROOT, "framework/src/main/java"), List.of(), a);
        assertArrayEquals(before, IndexDocument.bytes(a));
        assertEquals(List.of("own"), names(doc(a, "/external").path("response").path("fields")));
        assertEquals(List.of("inheritedFromFramework", "own"), names(doc(b, "/external").path("response").path("fields")));
        assertFalse(doc(b, "/external").has("unresolved"));
        assertArrayEquals(IndexDocument.bytes(b), IndexDocument.bytes(CallChainAnalyzer.enrich(root,
                List.of("framework/src/main/java", ROOT), List.of(), a)));
    }
}
