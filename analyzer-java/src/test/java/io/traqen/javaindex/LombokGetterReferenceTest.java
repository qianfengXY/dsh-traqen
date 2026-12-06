package io.traqen.javaindex;

import com.fasterxml.jackson.databind.JsonNode;
import com.fasterxml.jackson.databind.ObjectMapper;
import java.nio.file.Files;
import java.nio.file.Path;
import java.util.*;
import org.junit.jupiter.api.Test;
import static org.junit.jupiter.api.Assertions.*;

/** All generated fixtures are read-only analyzer input, never compiled or executed. */
class LombokGetterReferenceTest {
    private static final ObjectMapper JSON = new ObjectMapper();
    private static final List<String> ROOTS = List.of("src/main/java");

    private static Path fixture(String body, String members, String config) throws Exception {
        Path scratch = Path.of("../.toolchain/tmp").toAbsolutePath().normalize();
        Files.createDirectories(scratch);
        Path root = Files.createTempDirectory(scratch, "getter-reference-");
        source(root, "demo/Controller.java", """
                package demo;
                import java.util.*;
                import java.util.function.*;
                @org.springframework.web.bind.annotation.RestController
                public class Controller {
                  @org.springframework.web.bind.annotation.GetMapping("/references")
                  public void run() {
                """ + body + "\n}\n" + members + "\n}\n");
        if (config != null) Files.writeString(root.resolve("lombok.config"), config);
        return root;
    }
    private static void source(Path root, String path, String text) throws Exception {
        Path file = root.resolve("src/main/java").resolve(path);
        Files.createDirectories(file.getParent());
        Files.writeString(file, text);
    }
    private static CallChainAnalyzer.AnalysisResult analyze(Path root) throws Exception {
        return CallChainAnalyzer.analyze(root, ROOTS, List.of(), JavaHttpAnalyzer.analyze(root, ROOTS,
                "https://example.invalid/getter-reference.git", "0".repeat(40)));
    }
    private static JsonNode doc(CallChainAnalyzer.AnalysisResult result) { return JSON.valueToTree(result.document()); }
    private static Set<String> ids(JsonNode document) {
        Set<String> result = new TreeSet<>();
        document.path("nodes").forEach(n -> result.add(n.path("id").asText()));
        return result;
    }
    private static List<String> unresolved(JsonNode document) {
        List<String> result = new ArrayList<>();
        document.path("diagnostics").forEach(d -> {
            if (d.path("code").asText().equals("CALL_UNRESOLVED")) result.add(d.path("expression").asText());
        });
        return result;
    }
    private static void assertNoSyntheticGetters(CallChainAnalyzer.AnalysisResult result) {
        assertFalse(ids(doc(result)).stream().anyMatch(id -> id.contains("#get") || id.contains("#is")));
        assertEquals(0, result.metrics().lombokAccessorCalls(), "References are not method call expressions");
        assertEquals(result.metrics().totalCalls(), result.metrics().resolvedCalls() + result.metrics().unresolvedCalls());
    }

    @Test void dataFieldBooleanAndInheritedGenericReferencesInferRealOuterOverloads() throws Exception {
        var result = analyze(fixture("""
                List<Item> items = null;
                List<Child> children = null;
                consume(CollectionUtils.convertList(items, Item::getId));
                text(CollectionUtils.convertList(items, Item::getName));
                flags(CollectionUtils.convertList(items, Item::isReady));
                consume(CollectionUtils.convertList(children, Child::getValue));
                """, """
                @lombok.Data static class Item { Long id; @lombok.Getter String name; boolean ready; }
                @lombok.Getter static class Base<T> { private T value; }
                static class Child extends Base<Long> {}
                static class CollectionUtils {
                  static <T,R> List<R> convertList(Collection<T> source, Function<T,R> getter) { return null; }
                }
                void consume(List<Long> values) {}
                void consume(String wrong) {}
                void text(List<String> values) {}
                void flags(List<Boolean> values) {}
                """, null));
        assertEquals(List.of(), unresolved(doc(result)), doc(result).toPrettyString());
        assertTrue(ids(doc(result)).containsAll(Set.of("java:demo.Controller#consume(java.util.List)",
                "java:demo.Controller#text(java.util.List)", "java:demo.Controller#flags(java.util.List)")));
        assertFalse(ids(doc(result)).contains("java:demo.Controller#consume(java.lang.String)"));
        assertNoSyntheticGetters(result);
    }

    @Test void missingFieldsWrongNamesNonprojectAndUnsupportedConfigurationRemainDiagnosed() throws Exception {
        var result = analyze(fixture("""
                accept(Item::getMissing);
                accept(Item::getReady);
                List<String> strings = null;
                consume(convert(strings, String::getMissing));
                accept(Fluent::getId);
                accept(Prefixed::getId);
                """, """
                @lombok.Data static class Item { boolean ready; }
                @lombok.Data @lombok.experimental.Accessors(fluent=true) static class Fluent { Long id; }
                @lombok.Data @lombok.experimental.Accessors(prefix="m") static class Prefixed { Long mId; }
                void accept(Function<Item,Object> function) {}
                static <T,R> List<R> convert(Collection<T> source, Function<T,R> getter) { return null; }
                void consume(List<Long> values) {}
                """, null));
        assertEquals(List.of("accept(Item::getMissing)", "accept(Item::getReady)", "consume(convert(strings, String::getMissing))",
                "accept(Fluent::getId)", "accept(Prefixed::getId)"), unresolved(doc(result)));
        assertEquals(2, doc(result).path("diagnostics").findValuesAsText("code").stream().filter("LOMBOK_CONFIG_UNSUPPORTED"::equals).count());
        assertNoSyntheticGetters(result);
    }

    @Test void configurationCascadeAndFieldLevelGetterAreReused() throws Exception {
        var result = analyze(fixture("""
                field(OnlyField::getId);
                field(OnlyField::getOther);
                configured(Configured::getId);
                """, """
                static class OnlyField { @lombok.Getter Long id; Long other; }
                @lombok.Getter @lombok.experimental.Accessors(fluent=false, prefix={}) static class Configured { Long id; }
                void field(Function<OnlyField,Long> f) {}
                void configured(Function<Configured,Long> f) {}
                """, "lombok.accessors.fluent = true\nlombok.accessors.prefix += m\n"));
        // Explicit standard naming overrides unsupported defaults only on Configured.
        assertEquals(List.of("field(OnlyField::getId)", "field(OnlyField::getOther)"), unresolved(doc(result)));
        assertTrue(ids(doc(result)).contains("java:demo.Controller#configured(java.util.function.Function)"));
        assertEquals(1, doc(result).path("source").path("lombokConfigs").size());
        var field = analyze(fixture("field(OnlyField::getId);", """
                static class OnlyField { @lombok.Getter Long id; }
                void field(Function<OnlyField,Long> f) {}
                """, null));
        assertEquals(List.of(), unresolved(doc(field)));
        assertNoSyntheticGetters(field);
    }

    @Test void privateStaticShadowedAndWrongFunctionalInputAreNotGeneratedGetters() throws Exception {
        var result = analyze(fixture("""
                hidden(Hidden::getId);
                statics(StaticField::getId);
                wrong(Item::getId);
                wrongOutput(Item::getId);
                Item item = null;
                value(item::getId);
                Object Item = null;
                value(Item::getId);
                """, """
                @lombok.Data static class Item { Long id; }
                static class Hidden { @lombok.Getter(lombok.AccessLevel.PRIVATE) Long id; }
                static class StaticField { @lombok.Getter static Long id; }
                void hidden(Function<Hidden,Long> f) {}
                void statics(Function<StaticField,Long> f) {}
                void wrong(Function<String,Long> f) {}
                void wrongOutput(Function<Item,String> f) {}
                void value(Function<Item,Long> f) {}
                """, null));
        assertEquals(List.of("hidden(Hidden::getId)", "statics(StaticField::getId)", "wrong(Item::getId)",
                "wrongOutput(Item::getId)", "value(item::getId)", "value(Item::getId)"), unresolved(doc(result)), doc(result).toPrettyString());
        assertNoSyntheticGetters(result);
    }

    @Test void nestedMissingReferenceCannotBecomeAnObjectTypedCertainCallAndNativeReferencesStillWork() throws Exception {
        var result = analyze(fixture("""
                List<Item> items = null;
                consume(convertList(items, Item::getMissing));
                List<String> strings = null;
                integers(convertList(strings, String::length));
                """, """
                @lombok.Data static class Item { Long id; }
                static <T,R> List<R> convertList(Collection<T> values, Function<T,R> getter) { return null; }
                void consume(List<Long> values) {}
                void integers(List<Integer> values) {}
                """, null));
        assertEquals(Set.of("consume(convertList(items, Item::getMissing))", "convertList(items, Item::getMissing)"),
                new TreeSet<>(unresolved(doc(result))), doc(result).toPrettyString());
        assertFalse(ids(doc(result)).contains("java:demo.Controller#consume(java.util.List)"));
        assertTrue(ids(doc(result)).contains("java:demo.Controller#integers(java.util.List)"));
        assertNoSyntheticGetters(result);
    }

    @Test void realSameNamedMethodsKeepTheirNativeTypesIncludingPrivateAndStatic() throws Exception {
        var result = analyze(fixture("""
                Real real = null;
                PrivateReal hidden = null;
                picked(map(real, Real::getId));
                picked(map(hidden, PrivateReal::getId));
                picked(supply(StaticReal::getId));
                """, """
                @lombok.Data static class Real { Long id; public String getId() { return null; } }
                @lombok.Data static class PrivateReal { Long id; private String getId() { return null; } }
                @lombok.Data static class StaticReal { Long id; static String getId() { return null; } }
                static <T,R> R map(T source, Function<T,R> getter) { return null; }
                static <R> R supply(Supplier<R> getter) { return null; }
                void picked(String correct) {}
                void picked(Long wrong) {}
                """, null));
        assertEquals(List.of(), unresolved(doc(result)), doc(result).toPrettyString());
        assertTrue(ids(doc(result)).contains("java:demo.Controller#picked(java.lang.String)"));
        assertFalse(ids(doc(result)).contains("java:demo.Controller#picked(java.lang.Long)"));
        assertNoSyntheticGetters(result);
    }

    @Test void inheritedGenericGetterUsesDeclaringFileConfigurationNotSubclassSettings() throws Exception {
        Path root = fixture("""
                List<demo.model.Child> children = null;
                consume(convert(children, demo.model.Child::getValue));
                """, """
                static <T,R> List<R> convert(Collection<T> values, Function<T,R> getter) { return null; }
                void consume(List<Long> values) {}
                """, "lombok.accessors.fluent = true\n");
        source(root, "demo/model/base/Base.java", """
                package demo.model.base;
                @lombok.Getter public class Base<T> { private T value; }
                """);
        source(root, "demo/model/Child.java", """
                package demo.model;
                @lombok.experimental.Accessors(fluent=true)
                public class Child extends demo.model.base.Base<Long> {}
                """);
        Files.writeString(root.resolve("src/main/java/demo/model/base/lombok.config"), "lombok.accessors.fluent = false\n");
        var result = analyze(root);
        assertEquals(List.of(), unresolved(doc(result)), doc(result).toPrettyString());
        assertTrue(ids(doc(result)).contains("java:demo.Controller#consume(java.util.List)"));
        assertEquals(2, doc(result).path("source").path("lombokConfigs").size());
        assertNoSyntheticGetters(result);
    }

    @Test void wrapperChainResolvesTheNormalMapperOverloadAndAccessNotFallback() throws Exception {
        Path root = fixture("""
                Mapper mapper = null;
                mapper.update(new Item(), new com.baomidou.mybatisplus.core.conditions.query.LambdaQueryWrapper<Item>()
                    .eq(Item::getId, 1L).eq(Item::isReady, true));
                """, """
                @lombok.Data @com.baomidou.mybatisplus.annotation.TableName("item") static class Item { Long id; boolean ready; }
                interface Mapper extends com.baomidou.mybatisplus.core.mapper.BaseMapper<Item> {}
                """, null);
        source(root, "com/baomidou/mybatisplus/core/toolkit/support/SFunction.java", """
                package com.baomidou.mybatisplus.core.toolkit.support;
                public interface SFunction<T,R> extends java.util.function.Function<T,R>, java.io.Serializable {}
                """);
        source(root, "com/baomidou/mybatisplus/core/conditions/query/LambdaQueryWrapper.java", """
                package com.baomidou.mybatisplus.core.conditions.query;
                import com.baomidou.mybatisplus.core.toolkit.support.SFunction;
                public class LambdaQueryWrapper<T> {
                  public LambdaQueryWrapper<T> eq(SFunction<T,?> field, Object value) { return this; }
                }
                """);
        source(root, "com/baomidou/mybatisplus/core/mapper/BaseMapper.java", """
                package com.baomidou.mybatisplus.core.mapper;
                import com.baomidou.mybatisplus.core.conditions.query.LambdaQueryWrapper;
                public interface BaseMapper<T> {
                  default int update(T entity, LambdaQueryWrapper<T> wrapper) { return 0; }
                  default int update(T entity, String wrong) { return 0; }
                }
                """);
        var result = analyze(root);
        assertEquals(List.of(), unresolved(doc(result)), doc(result).toPrettyString());
        List<JsonNode> access = new ArrayList<>();
        doc(result).path("edges").forEach(e -> { if (e.path("kind").asText().equals("accesses")) access.add(e); });
        assertEquals(1, access.size());
        assertEquals("table:item", access.get(0).path("to").asText());
        assertEquals("write", access.get(0).path("operation").asText());
        assertEquals("certain", access.get(0).path("certainty").asText());
        assertFalse(access.get(0).has("resolution"), "Must use the ordinary resolved-overload path, not T6 rule two");
        assertEquals(3, result.metrics().resolvedCalls());
        assertNoSyntheticGetters(result);
    }
}
