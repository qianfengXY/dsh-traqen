package io.traqen.javaindex;

import com.fasterxml.jackson.databind.JsonNode;
import com.fasterxml.jackson.databind.ObjectMapper;
import com.networknt.schema.JsonSchemaFactory;
import com.networknt.schema.SpecVersion;
import java.nio.file.Files;
import java.nio.file.Path;
import java.util.*;
import org.junit.jupiter.api.Test;
import static org.junit.jupiter.api.Assertions.*;

/** Synthetic Java is source input only: never compiled/executed. All scratch stays in .toolchain. */
class LombokBuilderModelTest {
    private static final ObjectMapper JSON = new ObjectMapper();
    private static final List<String> ROOTS = List.of("src/main/java");
    private static final String REPO = "https://example.invalid/fixture.git";
    private static final String COMMIT = "0".repeat(40);

    private static Path fixture(String body, String declarations, String config) throws Exception {
        Path scratch = Path.of("../.toolchain/tmp").toAbsolutePath().normalize();
        Files.createDirectories(scratch);
        Path root = Files.createTempDirectory(scratch, "builder-test-");
        Path source = root.resolve("src/main/java/demo/Controller.java");
        Files.createDirectories(source.getParent());
        Files.writeString(source, """
                package demo;
                @org.springframework.web.bind.annotation.RestController
                public class Controller {
                    @org.springframework.web.bind.annotation.GetMapping("/builder")
                    public void run() {
                """ + body + "\n}\n" + declarations + "\n}\n");
        if (config != null) Files.writeString(root.resolve("lombok.config"), config);
        return root;
    }
    private static CallChainAnalyzer.AnalysisResult analyze(Path root) throws Exception {
        return CallChainAnalyzer.analyze(root, ROOTS, List.of(), JavaHttpAnalyzer.analyze(root, ROOTS, REPO, COMMIT));
    }
    private static JsonNode doc(CallChainAnalyzer.AnalysisResult result) { return JSON.valueToTree(result.document()); }
    private static List<String> unresolved(JsonNode doc) {
        List<String> result = new ArrayList<>();
        doc.path("diagnostics").forEach(d -> { if (d.path("code").asText().equals("CALL_UNRESOLVED")) result.add(d.path("expression").asText()); });
        return result;
    }
    private static Set<String> ids(JsonNode doc) {
        Set<String> result = new TreeSet<>();
        doc.path("nodes").forEach(n -> result.add(n.path("id").asText()));
        return result;
    }
    private static long unsupported(JsonNode doc) {
        long result = 0;
        for (JsonNode diagnostic : doc.path("diagnostics")) if (diagnostic.path("code").asText().equals("LOMBOK_BUILDER_UNSUPPORTED")) result++;
        return result;
    }
    private static void metrics(CallChainAnalyzer.AnalysisResult result, long resolved, long unresolved) {
        assertEquals(resolved, result.metrics().resolvedCalls());
        assertEquals(unresolved, result.metrics().unresolvedCalls());
        assertEquals(0, result.metrics().lombokAccessorCalls(), "Builders must never be charged to accessors");
        assertEquals(result.metrics().totalCalls(), result.metrics().resolvedCalls() + result.metrics().lombokAccessorCalls() + result.metrics().unresolvedCalls());
    }

    @Test void classConstructorStaticMethodAndToBuilderPropagateToRealOverloads() throws Exception {
        var result = analyze(fixture("""
                consume(Item.builder().name("x").build());
                consume(new Item().toBuilder().name("y").build());
                ctor(Ctor.builder().number(1).build());
                text(Factory.builder().number(2).build());
                """, """
                @lombok.Builder(toBuilder=true) static class Item { String name; }
                static class Ctor { @lombok.Builder Ctor(int number) {} }
                static class Factory { @lombok.Builder static String create(int number) { return null; } }
                void consume(Item value) {}
                void consume(String value) {}
                void ctor(Ctor value) {}
                void text(String value) {}
                void text(Integer value) {}
                """, null));
        assertEquals(List.of(), unresolved(doc(result)));
        assertEquals(0, unsupported(doc(result)));
        metrics(result, 16, 0);
        assertTrue(ids(doc(result)).containsAll(Set.of("java:demo.Controller#consume(demo.Controller.Item)",
                "java:demo.Controller#ctor(demo.Controller.Ctor)", "java:demo.Controller#text(java.lang.String)")));
        assertFalse(ids(doc(result)).contains("java:demo.Controller#consume(java.lang.String)"));
        assertFalse(ids(doc(result)).stream().anyMatch(id -> id.contains("Builder#")), "No synthetic nodes");
    }

    @Test void exclusionsDefaultsValueAndIncompatibleArgumentsAreConservative() throws Exception {
        var result = analyze(fixture("""
                consume(Item.builder().name("x").initial("settable").defaulted("d").build());
                Item.builder().constant("bad");
                Item.builder().global("bad");
                Item.builder().name(1);
                Item.builder().missing("bad");
                ValueItem.builder().fixed("bad");
                ValueItem.builder().mutable("ok").build();
                """, """
                @lombok.Builder static class Item {
                    String name; String initial="i"; final String constant="c"; static String global;
                    @lombok.Builder.Default final String defaulted="d";
                }
                @lombok.Value @lombok.Builder static class ValueItem {
                    String fixed="f"; @lombok.experimental.NonFinal String mutable="m";
                }
                void consume(Item value) {}
                """, null));
        assertEquals(List.of("Item.builder().constant(\"bad\")", "Item.builder().global(\"bad\")", "Item.builder().name(1)",
                "Item.builder().missing(\"bad\")", "ValueItem.builder().fixed(\"bad\")"), unresolved(doc(result)));
        assertEquals(0, unsupported(doc(result)));
        assertEquals(5, result.metrics().unresolvedCalls());
        assertEquals(0, result.metrics().lombokAccessorCalls());
    }

    @Test void explicitGenericArgumentsAndSpecializedToBuilderDoNotInventObjectInference() throws Exception {
        var result = analyze(fixture("""
                consume(Box.<String>builder().value("x").build().getValue());
                Box<String> value = null;
                consume(value.toBuilder().value("y").build().getValue());
                consume(Factory.<String>builder().value("z").build());
                consume(GenericFactory.<String>builder().value("a").build().getValue());
                GenericFactory<String> factoryValue = null;
                consume(factoryValue.toBuilder().value("b").build().getValue());
                Box.<String>builder().value(1);
                Box.builder().value("unproven").build();
                Box.<String, Integer>builder();
                Bounded.<String>builder();
                """, """
                @lombok.Builder(toBuilder=true) static class Box<T> { T value; T getValue() { return value; } }
                static class Factory { @lombok.Builder static <T> java.util.List<T> create(T value) { return null; } }
                static class GenericFactory<T> {
                    T value; T getValue() { return value; }
                    @lombok.Builder(toBuilder=true) static <U> GenericFactory<U> create(U value) { return null; }
                }
                @lombok.Builder static class Bounded<T extends Number> { T value; }
                void consume(String value) {}
                void consume(Object value) {}
                void consume(java.util.List<String> value) {}
                """, null));
        assertTrue(ids(doc(result)).contains("java:demo.Controller#consume(java.lang.String)"), doc(result).toPrettyString());
        assertTrue(ids(doc(result)).contains("java:demo.Controller#consume(java.util.List)"));
        assertFalse(ids(doc(result)).contains("java:demo.Controller#consume(java.lang.Object)"));
        assertEquals(List.of("Box.<String>builder().value(1)", "Box.builder()", "Box.builder().value(\"unproven\")",
                "Box.builder().value(\"unproven\").build()", "Box.<String, Integer>builder()", "Bounded.<String>builder()"), unresolved(doc(result)));
        // Primitive arguments are already syntactically rejected by JavaParser; no fallback may
        // turn the malformed source into graph facts. The model also guards primitive/void types.
        var primitive = analyze(fixture("Box.<int>builder();", "@lombok.Builder static class Box<T> { T value; }", null));
        assertTrue(ids(doc(primitive)).isEmpty());
        assertTrue(doc(primitive).path("diagnostics").toString().contains("JAVA_PARSE_ERROR"));
    }

    @Test void handwrittenPartialBuilderAndMethodsRemainRealAndNamesSuppressGeneration() throws Exception {
        var result = analyze(fixture("""
                consume(Item.builder().name("x").extra().build());
                Item.builder().blocked("bad");
                Real.builder().build();
                Suppressed.builder();
                """, """
                @lombok.Builder static class Item {
                    String name; String blocked;
                    public static class ItemBuilder {
                        public ItemBuilder extra() { return this; }
                        public void blocked() {}
                    }
                }
                @lombok.Builder static class Real {
                    public static RealBuilder builder() { return new RealBuilder(); }
                    public static class RealBuilder { public String build() { return null; } }
                }
                @lombok.Builder static class Suppressed { static void builder(int n) {} }
                void consume(Item value) {}
                """, null));
        assertEquals(List.of("Item.builder().blocked(\"bad\")", "Suppressed.builder()"), unresolved(doc(result)));
        assertTrue(ids(doc(result)).containsAll(Set.of("java:demo.Controller.Item.ItemBuilder#extra()",
                "java:demo.Controller.Real#builder()", "java:demo.Controller.Real.RealBuilder#build()")));
        assertFalse(ids(doc(result)).contains("java:demo.Controller.Item.ItemBuilder#build()"));
        assertEquals(0, unsupported(doc(result)));
    }

    @Test void unsupportedFeaturesDiagnoseEvenWhenRealNamesExistAndDoNotAssumeDefaultNames() throws Exception {
        var result = analyze(fixture("""
                Custom.builder(); Super.builder(); Singular.builder(); Via.builder(); Prefix.builder();
                Inner.builder(); Instance.builder(); GenericCtor.builder(); BadPartial.builder();
                """, """
                @lombok.Builder(builderMethodName="custom") static class Custom { static void builder(int n) {} }
                @lombok.experimental.SuperBuilder static class Super { static void builder(int n) {} }
                @lombok.Builder static class Singular { @lombok.Singular java.util.List<String> names; }
                @lombok.Builder(toBuilder=true) static class Via { @lombok.Builder.ObtainVia(method="read") String name; }
                @lombok.Builder @lombok.experimental.Accessors(prefix="m") static class Prefix { String mName; }
                @lombok.Builder class Inner { String name; }
                static class Instance { @lombok.Builder String make(String name) { return name; } }
                static class GenericCtor { @lombok.Builder <T> GenericCtor(T value) {} }
                @lombok.Builder static class BadPartial { class BadPartialBuilder {} }
                """, null));
        assertEquals(9, unsupported(doc(result)));
        assertEquals(9, result.metrics().unresolvedCalls());
        assertEquals(0, result.metrics().resolvedCalls());
    }

    @Test void configurationIsBoundedAndBuilderDirectivesIncludingClearRefuseDefaults() throws Exception {
        for (String config : List.of("lombok.builder.className = Custom\n", "clear lombok.builder.className\n", "lombok.builder.flagUsage = warning\n")) {
            var result = analyze(fixture("Item.builder().name(\"x\").build();", "@lombok.Builder static class Item { String name; }", config));
            assertEquals(1, unsupported(doc(result)), config);
            metrics(result, 0, 3);
            assertEquals(1, doc(result).path("source").path("lombokConfigs").size());
        }
        var fluent = analyze(fixture("Item.builder().name(\"x\").build();", "@lombok.Builder @lombok.experimental.Accessors(fluent=true) static class Item { String name; }",
                "lombok.accessors.fluent = true\n"));
        assertEquals(List.of(), unresolved(doc(fluent)), "Accessors fluent does not rename Builder methods");
        metrics(fluent, 3, 0);
        var prefix = analyze(fixture("Item.builder();", "@lombok.Builder static class Item { String mName; }", "lombok.accessors.prefix += m\n"));
        assertEquals(1, unsupported(doc(prefix)));
    }

    @Test void staticLegalityShadowingAndUnknownTypesAreNotGuessed() throws Exception {
        var plain = analyze(fixture("Item.toBuilder();", "@lombok.Builder(toBuilder=true) static class Item { String name; }", null));
        assertEquals(List.of("Item.toBuilder()"), unresolved(doc(plain)), "Class-name toBuilder is not an instance call");
        var result = analyze(fixture("""
                Item.toBuilder();
                Item item = null;
                item.toBuilder().build();
                Unknown Item = null;
                Item.builder();
                """, "@lombok.Builder(toBuilder=true) static class Item { String name; }", null));
        assertEquals(List.of("Item.toBuilder()", "Item.builder()"), unresolved(doc(result)), doc(result).toPrettyString());
        assertEquals(0, unsupported(doc(result)));
    }

    @Test void builderArgumentResolvesMapperWriteAccessWithoutSyntheticNodes() throws Exception {
        Path root = fixture("mapper.updateById(Item.builder().name(\"write\").build());", """
                Mapper mapper;
                @lombok.Builder @com.baomidou.mybatisplus.annotation.TableName("items") static class Item { String name; }
                interface Mapper extends com.baomidou.mybatisplus.core.mapper.BaseMapper<Item> {}
                """, null);
        Path library = root.resolve("src/main/java/com/baomidou/mybatisplus/core/mapper/BaseMapper.java");
        Files.createDirectories(library.getParent());
        Files.writeString(library, "package com.baomidou.mybatisplus.core.mapper; public interface BaseMapper<T> { int updateById(T value); }\n");
        var result = analyze(root);
        assertEquals(List.of(), unresolved(doc(result)));
        assertEquals(0, unsupported(doc(result)));
        metrics(result, 4, 0);
        List<JsonNode> writes = new ArrayList<>();
        doc(result).path("edges").forEach(e -> { if (e.path("kind").asText().equals("accesses")) writes.add(e); });
        assertEquals(1, writes.size());
        assertEquals("table:items", writes.get(0).path("to").asText());
        assertEquals("write", writes.get(0).path("operation").asText());
        assertEquals("certain", writes.get(0).path("certainty").asText());
        assertEquals(Set.of("http:GET /builder", "java:demo.Controller#run()", "table:items"),
                ids(JSON.valueToTree(HistoricalGolden.legacy(result.document()))));
    }

    @Test void methodBuilderClassNameComesFromReturnTypeAndRealPartialMethodIsTraversed() throws Exception {
        var result = analyze(fixture("consume(Factory.builder().number(1).partial().build());", """
                static class Factory {
                    @lombok.Builder static String make(int number) { return null; }
                    public static class StringBuilder { public StringBuilder partial() { return this; } }
                }
                void consume(String value) {}
                void consume(Factory value) {}
                """, null));
        assertEquals(List.of(), unresolved(doc(result)));
        assertTrue(ids(doc(result)).contains("java:demo.Controller.Factory.StringBuilder#partial()"));
        assertTrue(ids(doc(result)).contains("java:demo.Controller#consume(java.lang.String)"));
        assertFalse(ids(doc(result)).contains("java:demo.Controller#consume(demo.Controller.Factory)"));
        metrics(result, 5, 0);
    }

    @Test void incompatibleHandwrittenFieldsAndGenericBoundsDiagnoseWithoutNameSuppression() throws Exception {
        var result = analyze(fixture("Wrong.builder(); Flag.builder(); Generic.<String>builder(); Unknown.builder(); Good.builder().name(\"ok\").build();", """
                @lombok.Builder static class Wrong {
                    String name;
                    static void builder(int n) {}
                    public static class WrongBuilder { int name; }
                }
                @lombok.Builder static class Flag {
                    @lombok.Builder.Default String name="x";
                    public static class FlagBuilder { int name$set; }
                }
                @lombok.Builder static class Generic<T> {
                    T name;
                    public static class GenericBuilder<U extends Number> {}
                }
                @lombok.Builder static class Unknown {
                    String name;
                    public static class UnknownBuilder { Missing name; }
                }
                @lombok.Builder static class Good {
                    String name;
                    public static class GoodBuilder { String name; }
                }
                """, null));
        assertEquals(4, unsupported(doc(result)));
        assertEquals(List.of("Flag.builder()", "Generic.<String>builder()", "Unknown.builder()", "Wrong.builder()"), unresolved(doc(result)));
        metrics(result, 3, 4);
    }

    @Test void setterNamesMayCoincideWithBuilderToBuilderAndBuild() throws Exception {
        var result = analyze(fixture("Item.builder().builder(\"b\").toBuilder(\"t\").build(\"d\").build();", """
                @lombok.Builder static class Item { String builder; String toBuilder; String build; }
                """, null));
        assertEquals(List.of(), unresolved(doc(result)));
        metrics(result, 5, 0);
    }

    @Test void implicitStaticToBuilderInvalidMethodMappingAndWrongConstructorsAreRejected() throws Exception {
        var result = analyze(fixture("Item.invalid(); Bad.builder(); MissingMap.<String>builder(); WrongCtor.builder(); NoArgsOnly.builder();", """
                @lombok.Builder(toBuilder=true) static class Item { static void invalid() { toBuilder(); } }
                static class Bad { @lombok.Builder(toBuilder=true) static String make() { return null; } }
                static class MissingMap<T> { @lombok.Builder(toBuilder=true) static <U> MissingMap<String> make(U value) { return null; } }
                @lombok.Builder static class WrongCtor { String name; WrongCtor(int other) {} }
                @lombok.Builder @lombok.NoArgsConstructor static class NoArgsOnly { String name; }
                """, null));
        assertEquals(4, unsupported(doc(result)));
        assertTrue(unresolved(doc(result)).containsAll(List.of("toBuilder()", "Bad.builder()", "MissingMap.<String>builder()", "WrongCtor.builder()", "NoArgsOnly.builder()")));
    }

    @Test void constructorAndStaticMethodToBuilderRequireCompatibleOwnInstanceFields() throws Exception {
        var result = analyze(fixture("""
                Good good = null;
                consume(good.toBuilder().number(1).build());
                MissingCtor ctor = null; consume(ctor.toBuilder().build());
                WrongCtor.builder(); MissingStatic.builder(); WrongStatic.builder(); StaticField.builder(); GenericWrong.<String>builder();
                """, """
                static class Good { int number; @lombok.Builder(toBuilder=true) Good(int number) { this.number=number; } }
                static class MissingCtor { @lombok.Builder(toBuilder=true) MissingCtor(int missing) {} }
                static class WrongCtor { String number; @lombok.Builder(toBuilder=true) WrongCtor(int number) {} }
                static class MissingStatic { @lombok.Builder(toBuilder=true) static MissingStatic make(int missing) { return null; } }
                static class WrongStatic { String number; @lombok.Builder(toBuilder=true) static WrongStatic make(int number) { return null; } }
                static class StaticField { static int number; @lombok.Builder(toBuilder=true) static StaticField make(int number) { return null; } }
                static class GenericWrong<T> { String value; @lombok.Builder(toBuilder=true) static <U> GenericWrong<U> make(U value) { return null; } }
                void consume(Good value) {}
                void consume(MissingCtor value) {}
                """, null));
        assertEquals(6, unsupported(doc(result)));
        assertTrue(ids(doc(result)).contains("java:demo.Controller#consume(demo.Controller.Good)"));
        assertFalse(ids(doc(result)).contains("java:demo.Controller#consume(demo.Controller.MissingCtor)"));
        assertTrue(unresolved(doc(result)).containsAll(List.of("consume(ctor.toBuilder().build())", "ctor.toBuilder()", "ctor.toBuilder().build()",
                "WrongCtor.builder()", "MissingStatic.builder()", "WrongStatic.builder()", "StaticField.builder()", "GenericWrong.<String>builder()")));
        assertEquals(4, result.metrics().resolvedCalls());
    }

    @Test void unsupportedEnumRecordAndInterfaceOwnersDiagnoseWithoutCrashing() throws Exception {
        var result = analyze(fixture("consume(Item.builder().name(\"ok\").build());", """
                @lombok.Builder enum EnumOwner { ONE }
                @lombok.Builder record RecordOwner(String value) {}
                @lombok.Builder interface InterfaceOwner {}
                @lombok.Builder static class Item { String name; }
                void consume(Item value) {}
                """, null));
        assertEquals(3, unsupported(doc(result)));
        assertEquals(List.of(), unresolved(doc(result)));
        metrics(result, 4, 0);
    }

    @Test void independentCompleteGoldenSchemaAndTwoRunDeterminism() throws Exception {
        Path root = Path.of("src/test/resources/builder-golden");
        byte[] expected = HistoricalGolden.currentBytes(root.resolve("expected.json"));
        var first = analyze(root);
        var second = analyze(root);
        assertEquals(JSON.readTree(expected), JSON.valueToTree(HistoricalGolden.legacy(first.document())), "Legacy hand-authored golden, not recorded output");
        assertArrayEquals(expected, HistoricalGolden.legacyBytes(first.document()));
        assertArrayEquals(IndexDocument.bytes(first.document()), IndexDocument.bytes(second.document()));
        var schema = JsonSchemaFactory.getInstance(SpecVersion.VersionFlag.V202012)
                .getSchema(JSON.readTree(Files.readAllBytes(Path.of("../contract/traqen-index.schema.json"))));
        assertEquals(Set.of(), schema.validate(JSON.readTree(expected)));
        assertEquals(Set.of(), schema.validate(doc(first)));
        metrics(first, 4, 0);
    }
}
