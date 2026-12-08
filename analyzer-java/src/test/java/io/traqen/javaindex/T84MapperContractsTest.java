package io.traqen.javaindex;

import com.fasterxml.jackson.databind.JsonNode;
import com.fasterxml.jackson.databind.ObjectMapper;
import java.nio.file.*;
import java.util.*;
import org.junit.jupiter.api.Test;
import static org.junit.jupiter.api.Assertions.*;

/** Synthetic source only: no dependency build, application execution or model. */
class T84MapperContractsTest {
    private Path directory() throws Exception {
        Path base = Path.of("target/t84-fixtures").toAbsolutePath();
        Files.createDirectories(base);
        return Files.createTempDirectory(base, "mapper-");
    }
    private void put(Path root, String name, String text) throws Exception {
        Path file = root.resolve("src/main/java/" + name);
        Files.createDirectories(file.getParent());
        Files.writeString(file, text);
    }
    private JsonNode analyze(Path root) throws Exception {
        Path output = directory().resolve("index.json");
        Main.run(new String[]{"index", "--repo-root", root.toString(), "--archive-commit", "f".repeat(40), "--discover-roots", "--all-methods", "--no-config-values", "--framework-inference", "--out", output.toString()});
        return new ObjectMapper().readTree(Files.readAllBytes(output));
    }
    private List<JsonNode> edges(JsonNode index, String kind) {
        List<JsonNode> result = new ArrayList<>();
        index.path("edges").forEach(e -> { if (kind.equals(e.path("kind").asText())) result.add(e); });
        return result;
    }
    private void entity(Path root) throws Exception {
        put(root, "demo/Entity.java", "package demo; @com.baomidou.mybatisplus.annotation.TableName(\"items\") public class Entity { public Long id; }");
    }
    @Test void officialBatchDeleteAndReadContractsAreResolvedWithoutDependencyJars() throws Exception {
        Path root = directory(); entity(root);
        put(root, "demo/Mapper.java", "package demo; interface Mapper extends com.baomidou.mybatisplus.core.mapper.BaseMapper<Entity> {}");
        put(root, "demo/Consumer.java", """
            package demo;
            class Consumer {
              Mapper mapper;
              void run(){
                mapper.deleteByIds(java.util.List.of(1L));
                mapper.deleteByIds(java.util.List.of(1L),false);
                mapper.deleteBatchIds(java.util.List.of(2L));
                mapper.deleteByMap(java.util.Map.of("id",3L));
                mapper.selectByMap(java.util.Map.of("id",3L));
                mapper.selectMaps(null);
                mapper.selectObjs(null);
                mapper.selectPage(new com.baomidou.mybatisplus.extension.plugins.pagination.Page<Entity>(1,10),null);
                mapper.exists(null);
              }
            }
            """);
        JsonNode index = analyze(root);
        assertTrue(edges(index, "accesses").stream().anyMatch(e -> "write".equals(e.path("operation").asText())));
        assertTrue(edges(index, "accesses").stream().anyMatch(e -> "read".equals(e.path("operation").asText())));
        List<String> names = new ArrayList<>();
        for (JsonNode node : index.path("nodes")) if ("data_operation".equals(node.path("kind").asText())) names.add(node.path("methodName").asText());
        assertTrue(index.path("diagnostics").findValuesAsText("expression").stream().noneMatch(s -> s.contains("deleteByIds") || s.contains("deleteBatchIds") || s.contains("selectMaps") || s.contains("selectObjs") || s.contains("selectPage")), index.path("diagnostics").toString());
    }
    @Test void arbitraryTwoParameterSourceExtensionsSubstituteEveryGenericSlot() throws Exception {
        Path root = directory(); entity(root);
        put(root, "demo/View.java", "package demo; @com.baomidou.mybatisplus.annotation.TableName(\"not_entity\") class View {}");
        put(root, "demo/Extension.java", "package demo; interface Extension<V,T> extends com.baomidou.mybatisplus.core.mapper.BaseMapper<T> { default int deleteChosen(java.util.Collection<?> ids){ return deleteByIds(ids); } }");
        put(root, "demo/Middle.java", "package demo; interface Middle<X,Y> extends Extension<Y,X> {}");
        put(root, "demo/Mapper.java", "package demo; interface Mapper extends Middle<Entity,View> {}");
        put(root, "demo/Consumer.java", "package demo; class Consumer { Mapper mapper; void run(){mapper.deleteByIds(java.util.List.of(1L));mapper.selectById(1L);mapper.deleteChosen(java.util.List.of(2L));} }");
        JsonNode index = analyze(root);
        assertFalse(edges(index, "accesses").isEmpty());
        assertTrue(edges(index, "accesses").stream().allMatch(e -> "table:items".equals(e.path("to").asText())), edges(index,"accesses").toString());
        assertTrue(index.path("diagnostics").findValuesAsText("expression").stream().noneMatch(s -> s.startsWith("mapper.deleteByIds")));
    }
    @Test void wildcardTableAnnotationResolvesItsQualifiedLibraryIdentity() throws Exception {
        Path root=directory();
        put(root,"demo/Entity.java","package demo; import com.baomidou.mybatisplus.annotation.*; @TableName(\"items\") public class Entity { Long id; }");
        put(root,"demo/View.java","package demo; class View {}");
        put(root,"demo/Extension.java","package demo; interface Extension<T,V> extends com.baomidou.mybatisplus.core.mapper.BaseMapper<T> {}");
        put(root,"demo/Mapper.java","package demo; interface Mapper extends Extension<Entity,View> {}");
        put(root,"demo/Consumer.java","package demo; class Consumer { Mapper mapper; int remove(){return mapper.deleteByIds(java.util.List.of(1L));} }");
        JsonNode index=analyze(root);
        assertTrue(edges(index,"accesses").stream().anyMatch(e->"table:items".equals(e.path("to").asText()) && "write".equals(e.path("operation").asText())),index.toString());
    }
    @Test void customSourceFactoryIsACallNotAnInventedDataOperation() throws Exception {
        Path root=directory();entity(root);
        put(root,"demo/Extension.java","package demo; interface Extension<T> extends com.baomidou.mybatisplus.core.mapper.BaseMapper<T> { default Object criteria(){return new Object();} }");
        put(root,"demo/Mapper.java","package demo; interface Mapper extends Extension<Entity> {}");
        put(root,"demo/Consumer.java","package demo; class Consumer { Mapper mapper; void onlyFactory(){mapper.criteria();} }");
        JsonNode index=analyze(root);
        assertTrue(edges(index,"calls").stream().anyMatch(e->e.path("to").asText().contains("Extension#criteria")));
        assertTrue(edges(index,"accesses").isEmpty(),"a source-declared factory does not perform I/O");
    }
    @Test void unrelatedSameNamedInterfaceDoesNotBecomeAMapper() throws Exception {
        Path root = directory(); entity(root);
        put(root, "demo/BaseMapperPlus.java", "package demo; interface BaseMapperPlus<T,V> { int deleteByIds(java.util.Collection<?> ids); }");
        put(root, "demo/Mapper.java", "package demo; interface Mapper extends BaseMapperPlus<Entity,String> {}");
        put(root, "demo/Consumer.java", "package demo; class Consumer {Mapper mapper;void run(){mapper.deleteByIds(java.util.List.of(1L));}} ");
        assertTrue(edges(analyze(root), "accesses").isEmpty());
    }
    @Test void concreteProjectOverrideIsNotRelabeledAsFrameworkIo() throws Exception {
        Path root = directory(); entity(root);
        put(root, "demo/Mapper.java", "package demo; interface Mapper extends com.baomidou.mybatisplus.core.mapper.BaseMapper<Entity> { default int deleteByIds(java.util.Collection<?> ids){return 0;} }");
        put(root, "demo/Consumer.java", "package demo; class Consumer {Mapper mapper;void run(){mapper.deleteByIds(java.util.List.of(1L));}} ");
        assertTrue(edges(analyze(root), "accesses").isEmpty());
    }
    @Test void java21SwitchPatternsParseAndProduceSupportedFingerprints() throws Exception {
        Path root = directory();
        put(root, "demo/Patterns.java", """
            package demo;
            class Patterns {
              int size(Object value) {
                return switch(value) {
                  case null -> 0;
                  case java.util.Map<?,?> map -> map.size();
                  case Iterable<?> iterable -> 1;
                  default -> 2;
                };
              }
            }
            """);
        JsonNode index = analyze(root);
        assertTrue(index.path("diagnostics").findValuesAsText("code").stream().noneMatch("JAVA_PARSE_ERROR"::equals));
        assertTrue(index.path("nodes").findValuesAsText("id").stream().anyMatch(s -> s.contains("Patterns#size")));
        Path directory = directory(), names = directory.resolve("files.json"), output = directory.resolve("facts.json");
        Files.writeString(names, "[\"src/main/java/demo/Patterns.java\"]");
        Main.run(new String[]{"file-facts", "--repo-root", root.toString(), "--files-file", names.toString(), "--out", output.toString()});
        assertTrue(new ObjectMapper().readTree(Files.readAllBytes(output)).path("files").path("src/main/java/demo/Patterns.java").path("supported").asBoolean());
    }
    @Test void parseFailuresHaveOneChineseDiagnosticPerFileCodeAndLine() throws Exception {
        Path root = directory();
        put(root, "demo/Broken.java", "package demo; class Broken { void bad( { } }");
        JsonNode index = analyze(root);
        Set<String> keys = new HashSet<>();
        int count = 0;
        for (JsonNode d : index.path("diagnostics")) if ("JAVA_PARSE_ERROR".equals(d.path("code").asText())) {
            count++;
            assertTrue(keys.add(d.path("evidence").path("file").asText() + ':' + d.path("evidence").path("startLine").asText()));
            assertEquals("Java 源码无法解析，未提取该文件。", d.path("message").asText());
        }
        assertTrue(count > 0);
    }
}
