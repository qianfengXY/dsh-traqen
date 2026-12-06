package io.traqen.javaindex;

import com.fasterxml.jackson.databind.JsonNode;
import com.fasterxml.jackson.databind.ObjectMapper;
import java.nio.file.*;
import java.util.*;
import org.junit.jupiter.api.Test;
import static org.junit.jupiter.api.Assertions.*;

/** Synthetic source only. Neither source builds nor resource configuration is read. */
class FrameworkInferenceTest {
    private final ObjectMapper json = new ObjectMapper();
    private Path directory() throws Exception {
        Path base = Path.of("target", "tmp").toAbsolutePath(); Files.createDirectories(base);
        return Files.createTempDirectory(base, "framework-inference-");
    }
    private void put(Path root, String file, String value) throws Exception {
        Path target = root.resolve(file); Files.createDirectories(target.getParent()); Files.writeString(target, value);
    }
    private JsonNode run(Path repo, boolean enabled) throws Exception {
        Path out = directory().resolve("index.json");
        List<String> args = new ArrayList<>(List.of("index", "--repo-root", repo.toString(), "--archive-commit", "f".repeat(40),
                "--discover-roots", "--all-methods", "--no-config-values", "--out", out.toString()));
        if (enabled) args.add("--framework-inference");
        Main.run(args.toArray(String[]::new)); return json.readTree(Files.readAllBytes(out));
    }
    private boolean has(JsonNode doc, String id) { for (JsonNode n : doc.path("nodes")) if (n.path("id").asText().equals(id)) return true; return false; }
    private JsonNode relation(JsonNode doc, String from, String to, String kind) {
        for (JsonNode e : doc.path("edges")) if (e.path("from").asText().equals(from) && e.path("to").asText().equals(to) && e.path("kind").asText().equals(kind)) return e;
        return null;
    }
    @Test void suppliedModelsInvalidateNegativeSolverLookups() {
        var solver = new com.github.javaparser.symbolsolver.resolution.typesolvers.CombinedTypeSolver();
        solver.add(new com.github.javaparser.symbolsolver.resolution.typesolvers.ReflectionTypeSolver(true));
        assertFalse(solver.tryToSolveType("com.baomidou.mybatisplus.core.mapper.BaseMapper").isSolved());
        FrameworkInference.install(solver);
        var mapper=solver.tryToSolveType("com.baomidou.mybatisplus.core.mapper.BaseMapper");
        assertTrue(mapper.isSolved());
        assertTrue(solver.solveType("com.github.yulichang.base.MPJBaseMapper").getAllAncestors().stream()
                .anyMatch(t -> t.getQualifiedName().equals("com.baomidou.mybatisplus.core.mapper.BaseMapper")));
    }
    @Test void genericMpjMapperSourceWorksWithoutDependencyJarAndTestsRemainTestOnly() throws Exception {
        Path repo = directory();
        put(repo,"src/main/java/example/Entity.java", "package example; @com.baomidou.mybatisplus.annotation.TableName(\"generic_item\") class Entity {} ");
        put(repo,"src/main/java/example/Mapper.java", "package example; interface Mapper extends com.github.yulichang.base.MPJBaseMapper<Entity> {} ");
        put(repo,"src/main/java/example/Service.java", "package example; class Service { Mapper mapper; void save(){ mapper.insert(new Entity()); } }");
        put(repo,"src/test/java/example/ServiceTest.java", "package example; class ServiceTest { @org.junit.jupiter.api.Test void saves(){ new Service().save(); } }");
        JsonNode inferred = run(repo,true);
        assertTrue(has(inferred,"table:generic_item"));
        assertTrue(has(inferred,"dataop:example.Mapper#insert(example.Entity)"));
        assertNotNull(relation(inferred,"java:example.Service#save()","dataop:example.Mapper#insert(example.Entity)","calls"));
        assertNotNull(relation(inferred,"dataop:example.Mapper#insert(example.Entity)","table:generic_item","accesses"));
        assertTrue(has(inferred,"test:example.ServiceTest#saves"));
        assertFalse(has(inferred,"java:example.ServiceTest#saves()"));
        assertNotNull(relation(inferred,"test:example.ServiceTest#saves","java:example.Service#save()","exercises"));
        assertEquals("src/test/java",inferred.path("source").path("testRoots").get(0).asText());
        assertTrue(inferred.path("diagnostics").findValuesAsText("code").contains("FRAMEWORK_SOURCE_ONLY_PRIOR"));
        JsonNode legacy=run(repo,false);
        assertTrue(has(legacy,"java:example.ServiceTest#saves()"));
        assertFalse(has(legacy,"dataop:example.Mapper#insert(example.Entity)"));
    }
    @Test void fallbackIsSameOwnerUniqueArityOnlyAndExplicitlyAmbiguous() throws Exception {
        Path repo=directory();
        put(repo,"src/main/java/example/Local.java", """
                package example;
                class Local {
                  void entry(){ local(Missing.value()); overload(Missing.value()); foreign.local(Missing.value()); }
                  void local(Long value){}
                  void overload(Long value){}
                  void overload(String value){}
                  Missing foreign;
                }
                """);
        JsonNode doc=run(repo,true);
        JsonNode fallback=relation(doc,"java:example.Local#entry()","java:example.Local#local(java.lang.Long)","calls");
        assertNotNull(fallback); assertEquals("ambiguous",fallback.path("certainty").asText());
        for (JsonNode e:doc.path("edges")) if (e.path("from").asText().equals("java:example.Local#entry()") && e.path("kind").asText().equals("calls"))
            assertEquals("java:example.Local#local(java.lang.Long)", e.path("to").asText());
        assertTrue(doc.path("diagnostics").findValuesAsText("code").contains("SOURCE_UNIQUE_ARITY_INFERENCE"));
    }
    @Test void realSourceLibraryDeclarationWinsOverPrior() throws Exception {
        Path repo=directory();
        put(repo,"src/main/java/com/baomidou/mybatisplus/core/mapper/BaseMapper.java", "package com.baomidou.mybatisplus.core.mapper; public interface BaseMapper<T> { int customOnly(T value); }");
        put(repo,"src/main/java/example/Entity.java", "package example; class Entity {}");
        put(repo,"src/main/java/example/Mapper.java", "package example; interface Mapper extends com.baomidou.mybatisplus.core.mapper.BaseMapper<Entity> {} ");
        put(repo,"src/main/java/example/Service.java", "package example; class Service { Mapper mapper; void save(){mapper.insert(new Entity());} }");
        JsonNode doc=run(repo,true);
        assertFalse(has(doc,"dataop:example.Mapper#insert(example.Entity)"));
    }
}
