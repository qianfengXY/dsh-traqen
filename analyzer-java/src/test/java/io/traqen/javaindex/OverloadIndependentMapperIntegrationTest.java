package io.traqen.javaindex;

import com.fasterxml.jackson.databind.JsonNode;
import com.fasterxml.jackson.databind.ObjectMapper;
import java.nio.file.Files;
import java.nio.file.Path;
import java.util.ArrayList;
import java.util.List;
import java.util.Map;
import java.util.TreeMap;
import org.junit.jupiter.api.Test;
import static org.junit.jupiter.api.Assertions.*;

/** End-to-end rule-two assertions; synthetic source is parsed only, never executed. */
class OverloadIndependentMapperIntegrationTest {
    private static final ObjectMapper JSON = new ObjectMapper();
    private static final String BASE = "com.baomidou.mybatisplus.core.mapper.BaseMapper";
    private static final String CONTROLLER = "java:demo.Controller#run()";
    private static final List<String> ROOTS = List.of("src/main/java");
    private static final String OVERLOADS = "int update(T entity); int update(java.util.List<T> entities);";

    private static CallChainAnalyzer.AnalysisResult analyze(String body, String libraryMethods,
                                                            String mapper, Map<String, String> extras) throws Exception {
        Path scratch = Path.of("../.toolchain/tmp").toAbsolutePath().normalize();
        Files.createDirectories(scratch);
        Path root = Files.createTempDirectory(scratch, "mapper-integration-test-");
        Map<String, String> sources = new TreeMap<>(extras);
        sources.put("demo.Controller", """
                package demo;
                @org.springframework.web.bind.annotation.RestController
                public class Controller {
                    M mapper;
                    @org.springframework.web.bind.annotation.GetMapping("/mapper")
                    public void run() {
                """ + body + "\n}\n}\n");
        sources.put("demo.Entity", "package demo; @com.baomidou.mybatisplus.annotation.TableName(\"orders\") public class Entity {}");
        sources.put("com.baomidou.mybatisplus.annotation.TableName", "package com.baomidou.mybatisplus.annotation; public @interface TableName { String value(); }");
        sources.put(BASE, "package com.baomidou.mybatisplus.core.mapper; public interface BaseMapper<T> {" + libraryMethods + "}");
        sources.put("demo.M", "package demo; " + mapper);
        for (var entry : sources.entrySet()) {
            Path path = root.resolve("src/main/java").resolve(entry.getKey().replace('.', '/') + ".java");
            Files.createDirectories(path.getParent());
            Files.writeString(path, entry.getValue());
        }
        return CallChainAnalyzer.analyze(root, ROOTS, List.of(),
                JavaHttpAnalyzer.analyze(root, ROOTS, "https://example.invalid/fixture.git", "0".repeat(40)));
    }

    private static CallChainAnalyzer.AnalysisResult analyze(String body, String methods) throws Exception {
        return analyze(body, methods, "public interface M extends " + BASE + "<Entity> {}", Map.of());
    }

    private static JsonNode doc(CallChainAnalyzer.AnalysisResult result) { return JSON.valueToTree(HistoricalGolden.legacy(result.document())); }
    private static List<JsonNode> edges(JsonNode document, String kind) {
        List<JsonNode> result = new ArrayList<>();
        document.path("edges").forEach(edge -> { if (edge.path("kind").asText().equals(kind)) result.add(edge); });
        return result;
    }
    private static List<JsonNode> unresolved(JsonNode document) {
        List<JsonNode> result = new ArrayList<>();
        document.path("diagnostics").forEach(diagnostic -> {
            if (diagnostic.path("code").asText().equals("CALL_UNRESOLVED")) result.add(diagnostic);
        });
        return result;
    }
    private static JsonNode accessFrom(JsonNode document, String caller) {
        return edges(document, "accesses").stream().filter(edge -> edge.path("from").asText().equals(caller))
                .findFirst().orElseThrow(() -> new AssertionError("Missing table access from " + caller + ": " + document));
    }
    private static List<String> candidates(JsonNode edge) {
        List<String> result = new ArrayList<>();
        edge.path("candidates").forEach(value -> result.add(value.asText()));
        return result;
    }
    private static void assertFallback(JsonNode edge, List<String> candidates) {
        assertEquals("table:orders", edge.path("to").asText());
        assertEquals("write", edge.path("operation").asText());
        assertEquals("certain", edge.path("certainty").asText());
        assertEquals("overload_independent", edge.path("resolution").asText());
        assertEquals(candidates, candidates(edge));
    }

    @Test void failedOverloadKeepsDiagnosticAndMetricsButAddsOnlyCertainTableEvidence() throws Exception {
        var result = analyze("mapper.update(missing);", OVERLOADS);
        JsonNode document = doc(result);
        assertFallback(accessFrom(document, CONTROLLER), List.of(BASE + "#update(T)", BASE + "#update(java.util.List<T>)"));
        assertEquals(1, unresolved(document).size());
        assertEquals("mapper.update(missing)", unresolved(document).get(0).path("expression").asText());
        assertTrue(unresolved(document).get(0).path("message").asText().contains("overload_independent"));
        assertTrue(edges(document, "calls").isEmpty(), "No selected overload or dispatch target is invented");
        assertEquals(1, result.metrics().totalCalls());
        assertEquals(1, result.metrics().unresolvedCalls());
        assertEquals(0, result.metrics().resolvedCalls());
        assertEquals(0, result.metrics().lombokAccessorCalls());
    }

    @Test void boundProjectMapperDefaultMethodSupportsImplicitThis() throws Exception {
        JsonNode document = doc(analyze("mapper.work();", OVERLOADS, """
                public interface M extends com.baomidou.mybatisplus.core.mapper.BaseMapper<Entity> {
                    default void work() { update(missing); }
                }
                """, Map.of()));
        String caller = "java:demo.M#work()";
        assertFallback(accessFrom(document, caller), List.of(BASE + "#update(T)", BASE + "#update(java.util.List<T>)"));
        assertTrue(edges(document, "calls").stream().anyMatch(edge -> edge.path("to").asText().equals(caller)));
        assertFalse(edges(document, "calls").stream().anyMatch(edge -> edge.path("from").asText().equals(caller)));
        assertTrue(unresolved(document).stream().anyMatch(d -> d.path("expression").asText().equals("update(missing)")
                && d.path("message").asText().contains("overload_independent")));
    }

    @Test void projectSameNameCandidateRejectsAccessAndDoesNotMarkDiagnostic() throws Exception {
        JsonNode document = doc(analyze("mapper.update(missing);", OVERLOADS, """
                public interface M extends com.baomidou.mybatisplus.core.mapper.BaseMapper<Entity> {
                    int update(String custom);
                }
                """, Map.of()));
        assertTrue(edges(document, "accesses").isEmpty());
        assertEquals(1, unresolved(document).size());
        assertFalse(unresolved(document).get(0).path("message").asText().contains("overload_independent"));
        assertTrue(edges(document, "calls").isEmpty());
    }

    @Test void incompatibleProjectArityIsExcludedAndLibraryVarargsAcceptExpandedArguments() throws Exception {
        String methods = OVERLOADS + "int update(String prefix, T... entities);";
        JsonNode document = doc(analyze("""
                mapper.update(missing);
                mapper.update(missing, alsoMissing, stillMissing);
                """, methods, """
                public interface M extends com.baomidou.mybatisplus.core.mapper.BaseMapper<Entity> {
                    int update(Entity first, Entity second);
                }
                """, Map.of()));
        assertFallback(accessFrom(document, CONTROLLER), List.of(BASE + "#update(T)",
                BASE + "#update(java.lang.String,T...)", BASE + "#update(java.util.List<T>)"));
        assertEquals(2, accessFrom(document, CONTROLLER).path("evidences").size());
        assertEquals(2, unresolved(document).size());
        assertTrue(unresolved(document).stream().allMatch(d -> d.path("message").asText().contains("overload_independent")));
        assertTrue(edges(document, "calls").isEmpty());
    }

    @Test void unboundBaseMapperXDefaultMethodNeverGetsConcreteReceiverEntityByCallSite() throws Exception {
        JsonNode document = doc(analyze("mapper.work();", OVERLOADS,
                "public interface M extends framework.BaseMapperX<Entity> {}", Map.of("framework.BaseMapperX", """
                package framework;
                public interface BaseMapperX<T> extends com.baomidou.mybatisplus.core.mapper.BaseMapper<T> {
                    default void work() { update(missing); }
                }
                """)));
        String genericCaller = "java:framework.BaseMapperX#work()";
        assertTrue(edges(document, "calls").stream().anyMatch(edge -> edge.path("to").asText().equals(genericCaller)),
                "The generic source body really was visited");
        assertFalse(edges(document, "accesses").stream().anyMatch(edge -> edge.path("from").asText().equals(genericCaller)));
        assertTrue(unresolved(document).stream().anyMatch(d -> d.path("expression").asText().equals("update(missing)")
                && !d.path("message").asText().contains("overload_independent")));
    }

    @Test void normallyResolvedLibraryCallDoesNotGetFallbackMetadata() throws Exception {
        var result = analyze("mapper.update(new Entity());", OVERLOADS);
        JsonNode document = doc(result);
        JsonNode edge = accessFrom(document, CONTROLLER);
        assertEquals("write", edge.path("operation").asText());
        assertEquals("certain", edge.path("certainty").asText());
        assertFalse(edge.has("resolution"));
        assertFalse(edge.has("candidates"));
        assertTrue(unresolved(document).isEmpty());
        assertEquals(1, result.metrics().resolvedCalls());
        assertEquals(0, result.metrics().unresolvedCalls());
    }

    @Test void multipleFailedSitesMergeEvidenceAndSortedCandidateUnionWithoutCalls() throws Exception {
        String methods = OVERLOADS + "int delete(T entity, long mode); int delete(String prefix, T... entities);";
        JsonNode document = doc(analyze("mapper.update(missing);\nmapper.delete(missing, alsoMissing);", methods));
        List<JsonNode> accesses = edges(document, "accesses");
        assertEquals(1, accesses.size());
        assertFallback(accesses.get(0), List.of(BASE + "#delete(T,long)", BASE + "#delete(java.lang.String,T...)",
                BASE + "#update(T)", BASE + "#update(java.util.List<T>)"));
        assertEquals(2, accesses.get(0).path("evidences").size());
        assertEquals(2, unresolved(document).size());
        assertTrue(edges(document, "calls").isEmpty());
    }

    @Test void unknownNamedLibraryOverloadsRemainUnresolvedWithoutTableInference() throws Exception {
        JsonNode document = doc(analyze("mapper.save(missing);", "int save(T entity); int save(java.util.List<T> entities);"));
        assertTrue(edges(document, "accesses").isEmpty());
        assertEquals(1, unresolved(document).size());
        assertFalse(unresolved(document).get(0).path("message").asText().contains("overload_independent"));
    }
}
