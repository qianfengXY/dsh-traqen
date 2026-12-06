package io.traqen.javaindex;

import com.github.javaparser.StaticJavaParser;
import com.github.javaparser.ast.expr.MethodCallExpr;
import java.nio.file.*;
import java.util.*;
import org.junit.jupiter.api.Test;
import org.junit.jupiter.api.io.TempDir;
import static io.traqen.javaindex.IndexDocument.object;
import static org.junit.jupiter.api.Assertions.*;

class NoiseClassificationTest {
    @TempDir Path root;
    @SuppressWarnings("unchecked")
    private CallChainAnalyzer.AnalysisResult analyze(String source, String... expressions) throws Exception {
        Path file = root.resolve("src/main/java/Example.java"); Files.createDirectories(file.getParent()); Files.writeString(file, source);
        var http = JavaHttpAnalyzer.analyze(root, List.of("src/main/java"), "https://example.invalid/test.git", "0".repeat(40));
        var diagnostics = (List<Map<String,Object>>) http.get("diagnostics");
        var ast = StaticJavaParser.parse(source);
        for (String expression : expressions) {
            var call = ast.findAll(MethodCallExpr.class).stream().filter(c -> c.getTokenRange().orElseThrow().toString().equals(expression)).findFirst().orElseThrow();
            diagnostics.add(object("code", "CALL_UNRESOLVED", "message", "Historical failure retained.", "reason", "SYMBOL_UNSOLVED", "expression", expression,
                    "evidence", object("file", "src/main/java/Example.java", "startLine", call.getBegin().orElseThrow().line, "endLine", call.getEnd().orElseThrow().line)));
        }
        return CallChainAnalyzer.analyze(root, List.of("src/main/java"), List.of(), http);
    }
    @SuppressWarnings("unchecked")
    private String category(CallChainAnalyzer.AnalysisResult result, String expression) {
        return ((List<Map<String,Object>>)result.document().get("diagnostics")).stream().filter(d -> expression.equals(d.get("expression"))).map(d -> String.valueOf(d.get("category"))).findFirst().orElseThrow();
    }
    @Test void declaredInheritedFieldsAndNestedSourceGenericCallbacksProvideProof() throws Exception {
        var result = analyze("""
            import org.springframework.web.bind.annotation.*;
            import lombok.Data;
            import java.util.*;
            import java.util.function.Consumer;
            @RestController class Example {
              @GetMapping("/x") void entry(List<Child> list, Map<Long, Child> map) {
                list.forEach(item -> { item.getName(); Tools.find(map, 1L, value -> value.setName(item.getName())); });
              }
            }
            @Data class Parent { private String name; }
            class Child extends Parent { }
            class Tools { static <K,V> void find(Map<K,V> map, K key, Consumer<V> callback) { } }
            """, "item.getName()", "value.setName(item.getName())");
        assertEquals("accessor", category(result, "item.getName()"));
        assertEquals("accessor", category(result, "value.setName(item.getName())"));
        assertTrue(result.classificationProofs().stream().anyMatch(p -> String.valueOf(p.get("typeEvidence")).contains("Parent")));
    }
    @Test void sourceBodiesAndLombokAreNotInferredFromMethodSpelling() throws Exception {
        var result = analyze("""
            import org.springframework.web.bind.annotation.*;
            @RestController class Example {
              @GetMapping("/x") void entry(Bean bean, Missing missing) {
                bean.getName(); bean.setName("a"); bean.getWork(); bean.getAbsent(); missing.getName(); bean.eq("a", "b");
                bean.setBroad(new Object()); bean.getWide().getName();
              }
            }
            class Bean {
              String name; Object broad; Bean wide;
              void setBroad(String value) { this.broad = value; }
              Object getWide() { return this.wide; }
              String getName() { return this.name; }
              void setName(String value) { this.name = value; }
              String getWork() { System.out.println("business"); return name; }
              Object eq(Object a, Object b) { return this; }
            }
            """, "bean.getName()", "bean.setName(\"a\")", "bean.getWork()", "bean.getAbsent()", "missing.getName()", "bean.eq(\"a\", \"b\")", "bean.setBroad(new Object())", "bean.getWide().getName()");
        assertEquals("accessor", category(result, "bean.getName()"));
        assertEquals("accessor", category(result, "bean.setName(\"a\")"));
        for (String call : List.of("bean.getWork()", "bean.getAbsent()", "missing.getName()", "bean.eq(\"a\", \"b\")", "bean.setBroad(new Object())")) assertEquals("unknown", category(result, call));
        // T47 conservatively labels Object-scoped failures as library; T48 must preserve that old category.
        assertEquals("library", category(result, "bean.getWide().getName()"));
    }
    @Test void businessOverrideStopsInheritedLombokProofAndArrayOverloadDoesNotHideCollectionBinding() throws Exception {
        var result = analyze("""
            import org.springframework.web.bind.annotation.*;
            import lombok.Data;
            import java.util.*;
            import java.util.function.Function;
            @RestController class Example {
              @GetMapping("/x") void entry(Child child, List<Parent> list) {
                child.getName(); Tools.convert(list, p -> p.getName());
              }
            }
            @Data class Parent { String name; }
            class Child extends Parent { String getName() { business(); return name; } void business() { } }
            class Tools {
              static <T,U> List<U> convert(T[] values, Function<T,U> f) { return null; }
              static <T,U> List<U> convert(Collection<T> values, Function<T,U> f) { return null; }
            }
            """, "child.getName()", "p.getName()");
        assertEquals("unknown", category(result, "child.getName()"));
        assertEquals("accessor", category(result, "p.getName()"));
    }
    @Test void builderUsesValidatedRealSlotsAndRejectsLookalikesUnknownArgumentsAndMissingSlots() throws Exception {
        var result = analyze("""
            import org.springframework.web.bind.annotation.*;
            import lombok.Builder;
            import lombok.Data;
            @RestController class Example {
              @GetMapping("/x") void entry(Bean input) {
                Bean.builder().name("x").build(); Bean.builder().name(absent()); Bean.builder().missing("x");
                Bean.builder().count(input.getCount() + 1).build();
                Fake.builder().name("x");
              }
            }
            @Builder @Data class Bean { String name; Integer count; }
            class Fake { static Fake builder() { return new Fake(); } Fake name(String x) { return this; } }
            """, "Bean.builder().name(\"x\")", "Bean.builder().name(\"x\").build()", "Bean.builder().name(absent())", "Bean.builder().missing(\"x\")", "Fake.builder().name(\"x\")", "Bean.builder().count(input.getCount() + 1).build()");
        assertEquals("accessor", category(result, "Bean.builder().name(\"x\")"));
        assertEquals("accessor", category(result, "Bean.builder().name(\"x\").build()"));
        assertEquals("accessor", category(result, "Bean.builder().count(input.getCount() + 1).build()"));
        for (String call : List.of("Bean.builder().name(absent())", "Bean.builder().missing(\"x\")", "Fake.builder().name(\"x\")")) assertEquals("unknown", category(result, call));
    }
    @Test void exactWrapperAncestryAndCallbackAreRequiredAndOverridesRejected() throws Exception {
        Path wrapper = root.resolve("src/main/java/com/baomidou/mybatisplus/core/conditions/query/LambdaQueryWrapper.java"); Files.createDirectories(wrapper.getParent());
        Files.writeString(wrapper, """
            package com.baomidou.mybatisplus.core.conditions.query;
            import java.util.function.Consumer;
            public class LambdaQueryWrapper<T> {
              public LambdaQueryWrapper<T> eq(Object field, Object value) { return this; }
              public LambdaQueryWrapper<T> and(Consumer<LambdaQueryWrapper<T>> callback) { return this; }
            }
            """);
        var result = analyze("""
            import org.springframework.web.bind.annotation.*;
            import com.baomidou.mybatisplus.core.conditions.query.LambdaQueryWrapper;
            @RestController class Example {
              @GetMapping("/x") void entry() {
                new LambdaQueryWrapper<String>().eq("id", absent());
                new Derived().and(w -> w.eq("id", absent()));
                new Override().eq("id", absent());
              }
            }
            class Derived extends LambdaQueryWrapper<String> { }
            class Override extends LambdaQueryWrapper<String> { public Override eq(Object a, Object b) { business(); return this; } void business() { } }
            """, "new LambdaQueryWrapper<String>().eq(\"id\", absent())", "w.eq(\"id\", absent())", "new Override().eq(\"id\", absent())");
        assertEquals("query_condition", category(result, "new LambdaQueryWrapper<String>().eq(\"id\", absent())"));
        assertEquals("query_condition", category(result, "w.eq(\"id\", absent())"));
        assertEquals("unknown", category(result, "new Override().eq(\"id\", absent())"));
    }
}
