package io.traqen.javaindex;

import java.nio.file.*;
import java.util.*;
import org.junit.jupiter.api.Test;
import org.junit.jupiter.api.io.TempDir;
import static io.traqen.javaindex.IndexDocument.object;
import static org.junit.jupiter.api.Assertions.*;

class UnresolvedCallsTest {
    @TempDir Path root;
    @Test void fiveCategoriesAndProofPrecedenceAreDeterministic() {
        assertEquals("library", UnresolvedCallClassification.category(false, false, false, true));
        assertEquals("wrapper", UnresolvedCallClassification.category(false, false, true, true));
        assertEquals("generated", UnresolvedCallClassification.category(true, false, true, true));
        assertEquals("framework", UnresolvedCallClassification.category(false, true, false, true));
        assertEquals("unknown", UnresolvedCallClassification.category(false, false, false, false));
    }
    @Test void inheritedProjectTypesAndAbsentProofNeverBecomeLibraries() {
        assertEquals("unknown", UnresolvedCallClassification.category(false, false, false, false));
    }
    @SuppressWarnings("unchecked")
    @Test void everyDiagnosticRetainsItsTextAndHasExactMethodOwnership() throws Exception {
        Path fixture = Path.of("src/test/resources/call-fixtures/lombok");
        var http = JavaHttpAnalyzer.analyze(fixture, List.of("src/main/java"), "https://example.invalid/test.git", "0".repeat(40));
        var doc = CallChainAnalyzer.enrich(fixture, List.of("src/main/java"), List.of(), http);
        List<Map<String,Object>> nodes = (List<Map<String,Object>>)doc.get("nodes");
        List<Map<String,Object>> diagnostics = (List<Map<String,Object>>)doc.get("diagnostics");
        assertEquals(5, diagnostics.size());
        for (var diagnostic : diagnostics) {
            assertEquals("CALL_UNRESOLVED", diagnostic.get("code"));
            assertEquals("unknown", diagnostic.get("category"));
            assertEquals(false, diagnostic.get("filled"));
            var owner = nodes.stream().filter(n -> n.get("id").equals(diagnostic.get("sourceMethod"))).findFirst().orElseThrow();
            assertTrue(((List<Map<String,Object>>)owner.get("unresolvedCalls")).stream()
                    .anyMatch(u -> u.get("expression").equals(diagnostic.get("expression")) && u.get("evidence").equals(diagnostic.get("evidence"))));
        }
    }
    @SuppressWarnings("unchecked")
    @Test void generatedLambdaBindsSourceGenericAndTargetsDeclarationNotImplementation() throws Exception {
        Path java = root.resolve("src/main/java/Example.java"); Files.createDirectories(java.getParent());
        Files.writeString(java, """
            import org.springframework.web.bind.annotation.*;
            import org.mapstruct.Mapper;
            import java.util.Collection;
            import java.util.List;
            import java.util.function.Function;
            @RestController class Example {
              @GetMapping("/convert") void entry() { Converter.INSTANCE.convertList(List.of(new Bean())); }
            }
            class Bean { }
            @Mapper interface Converter {
              Converter INSTANCE = null;
              Bean convert(Bean bean);
              String convert(String bean);
              default List<Bean> convertList(List<Bean> beans) { return CollectionsTool.map(beans, bean -> convert(bean)); }
            }
            class CollectionsTool {
              static <T,U> List<U> map(Collection<T> from, Function<T,U> function) { return null; }
              static <T,U> List<U> map(T[] from, Function<T,U> function) { return null; }
            }
            """);
        var http = JavaHttpAnalyzer.analyze(root, List.of("src/main/java"), "https://example.invalid/test.git", "0".repeat(40));
        ((List<Map<String,Object>>)http.get("diagnostics")).add(object("code","CALL_UNRESOLVED","message","Historical resolver failure.",
                "evidence",object("file","src/main/java/Example.java","startLine",14,"endLine",14),"expression","convert(bean)","reason","SYMBOL_UNSOLVED"));
        var doc = CallChainAnalyzer.enrich(root, List.of("src/main/java"), List.of(), http);
        var diagnostics = (List<Map<String,Object>>)doc.get("diagnostics");
        var diagnostic = diagnostics.stream().filter(d -> d.get("expression") != null && d.get("expression").equals("convert(bean)")).findFirst().orElseThrow();
        assertEquals("generated", diagnostic.get("category")); assertEquals(true, diagnostic.get("filled"));
        var edges = (List<Map<String,Object>>)doc.get("edges");
        assertTrue(edges.stream().anyMatch(e -> e.get("kind").equals("calls") && e.get("from").equals("java:Converter#convertList(java.util.List)") && e.get("to").equals("java:Converter#convert(Bean)")));
        assertFalse(edges.stream().anyMatch(e -> e.get("kind").equals("implemented_by")), "No generated implementation is invented");
    }
    @SuppressWarnings("unchecked")
    @Test void frameworkDiagnosticPointsToProvenDataOperationPath() throws Exception {
        Path fixture = Path.of("src/test/resources/call-fixtures/mappers");
        var http = JavaHttpAnalyzer.analyze(fixture, List.of("src/main/java"), "https://example.invalid/test.git", "0".repeat(40));
        ((List<Map<String,Object>>)http.get("diagnostics")).add(object("code","CALL_UNRESOLVED","message","Historical resolver failure.",
                "evidence",object("file","src/main/java/demo/Controller.java","startLine",25,"endLine",25),"expression","good.selectOne()","reason","SYMBOL_UNSOLVED"));
        var doc = CallChainAnalyzer.enrich(fixture, List.of("src/main/java"), List.of(), http);
        var diagnostic = ((List<Map<String,Object>>)doc.get("diagnostics")).stream()
                .filter(d -> "good.selectOne()".equals(d.get("expression"))).findFirst().orElseThrow();
        assertEquals("framework", diagnostic.get("category")); assertEquals(true, diagnostic.get("filled"));
        assertFalse(((List<?>)diagnostic.get("edgeIds")).isEmpty());
    }
    @SuppressWarnings("unchecked")
    @Test void inheritedExternalMethodOnProjectReceiverIsNotLibrary() throws Exception {
        Path java = root.resolve("src/main/java/Example.java"); Files.createDirectories(java.getParent());
        Files.writeString(java, """
            import org.springframework.web.bind.annotation.*;
            @RestController class Example extends java.util.ArrayList<String> {
              @GetMapping("/inherited") void entry() { get(absent()); this.get(absent()); }
            }
            """);
        var http = JavaHttpAnalyzer.analyze(root, List.of("src/main/java"), "https://example.invalid/test.git", "0".repeat(40));
        var doc = CallChainAnalyzer.enrich(root, List.of("src/main/java"), List.of(), http);
        var diagnostics = (List<Map<String,Object>>)doc.get("diagnostics");
        for (var diagnostic : diagnostics) if ("CALL_UNRESOLVED".equals(diagnostic.get("code")) && diagnostic.get("expression").toString().contains("get("))
            assertEquals("unknown", diagnostic.get("category"));
    }
    @SuppressWarnings("unchecked")
    @Test void wrapperRequiresEveryNestedBusinessCallToHaveAnEdge() throws Exception {
        Path java = root.resolve("src/main/java/Example.java"); Files.createDirectories(java.getParent());
        Files.writeString(java, """
            import org.springframework.web.bind.annotation.*;
            import java.util.Map;
            @RestController class Example {
              @GetMapping("/ok") void entry(Map<String,String> map) {
                missing(() -> business());
                missing(() -> { business(); absent(); });
                map.get(absent());
              }
              void business() { }
            }
            """);
        var http = JavaHttpAnalyzer.analyze(root, List.of("src/main/java"), "https://example.invalid/test.git", "0".repeat(40));
        var doc = CallChainAnalyzer.enrich(root, List.of("src/main/java"), List.of(), http);
        var diagnostics = (List<Map<String,Object>>)doc.get("diagnostics");
        assertTrue(diagnostics.stream().anyMatch(d -> "wrapper".equals(d.get("category")) && d.get("expression").toString().contains("missing(() -> business())")));
        assertTrue(diagnostics.stream().anyMatch(d -> "unknown".equals(d.get("category")) && d.get("expression").toString().contains("business(); absent();")));
        assertTrue(diagnostics.stream().anyMatch(d -> "library".equals(d.get("category")) && d.get("expression").equals("map.get(absent())")));
    }
}
