package io.traqen.javaindex;

import com.github.javaparser.JavaParser;
import com.github.javaparser.ParserConfiguration;
import com.github.javaparser.ast.body.TypeDeclaration;
import com.github.javaparser.resolution.model.typesystem.ReferenceTypeImpl;
import com.github.javaparser.resolution.types.ResolvedReferenceType;
import com.github.javaparser.symbolsolver.JavaSymbolSolver;
import com.github.javaparser.symbolsolver.resolution.typesolvers.CombinedTypeSolver;
import com.github.javaparser.symbolsolver.resolution.typesolvers.JavaParserTypeSolver;
import com.github.javaparser.symbolsolver.resolution.typesolvers.ReflectionTypeSolver;
import java.nio.file.Files;
import java.nio.file.Path;
import java.util.HashMap;
import java.util.List;
import java.util.Map;
import java.util.Optional;
import java.util.Set;
import java.util.TreeMap;
import org.junit.jupiter.api.Test;
import static org.junit.jupiter.api.Assertions.*;

/** Synthetic source input only; does not execute corpus code or change checked-in fixtures. */
class OverloadIndependentMapperAccessTest {
    private static final String BASE = "com.baomidou.mybatisplus.core.mapper.BaseMapper";
    private static final String BASE_X = "framework.BaseMapperX";
    private static final String MAPPER = "demo.M";

    private record Fixture(Map<String, TypeDeclaration<?>> sources, ResolvedReferenceType receiver) {
        Optional<OverloadIndependentMapperAccess.Result> resolve(String name, int arity) {
            return resolve(name, arity, Set.of());
        }
        Optional<OverloadIndependentMapperAccess.Result> resolve(String name, int arity, Set<String> duplicates) {
            return new OverloadIndependentMapperAccess(sources, duplicates).resolve(receiver, name, arity);
        }
    }

    private static Fixture fixture(String libraryMethods, String mapperDeclaration, Map<String, String> extra) throws Exception {
        Map<String, String> sources = new TreeMap<>(extra);
        sources.put(BASE, "package com.baomidou.mybatisplus.core.mapper; public interface BaseMapper<T> {"
                + libraryMethods + "}");
        sources.put("demo.Entity", "package demo; public class Entity {}");
        sources.put(MAPPER, "package demo; " + mapperDeclaration);
        Path scratch = Path.of("../.toolchain/tmp").toAbsolutePath().normalize();
        Files.createDirectories(scratch);
        Path root = Files.createTempDirectory(scratch, "mapper-overloads-test-");
        for (var entry : sources.entrySet()) {
            Path path = root.resolve(entry.getKey().replace('.', '/') + ".java");
            Files.createDirectories(path.getParent());
            Files.writeString(path, entry.getValue());
        }
        var solver = new CombinedTypeSolver(new ReflectionTypeSolver(), new JavaParserTypeSolver(root));
        var parser = new JavaParser(new ParserConfiguration()
                .setLanguageLevel(ParserConfiguration.LanguageLevel.JAVA_17)
                .setSymbolResolver(new JavaSymbolSolver(solver)));
        Map<String, TypeDeclaration<?>> declarations = new TreeMap<>();
        for (String name : sources.keySet()) {
            var result = parser.parse(root.resolve(name.replace('.', '/') + ".java"));
            assertTrue(result.isSuccessful(), () -> result.getProblems().toString());
            var unit = result.getResult().orElseThrow();
            for (TypeDeclaration<?> type : unit.findAll(TypeDeclaration.class)) {
                declarations.put(type.getFullyQualifiedName().orElseThrow(), type);
            }
        }
        var receiver = new ReferenceTypeImpl(declarations.get(MAPPER).resolve());
        return new Fixture(declarations, receiver);
    }

    private static Fixture fixture(String methods) throws Exception {
        return fixture(methods, "public interface M extends " + BASE + "<Entity> {}", Map.of());
    }

    @Test void allLibraryWritesReturnEverySortedFullDeclarationSignature() throws Exception {
        Fixture source = fixture("""
                int update(T entity);
                int update(java.util.Collection<T> entities);
                int update(T... entities);
                int update(T entity, int mode);
                int selectById(long id);
                """);
        var result = source.resolve("update", 1).orElseThrow();
        assertEquals("write", result.operation());
        assertEquals(List.of(BASE + "#update(T)", BASE + "#update(T...)",
                BASE + "#update(java.util.Collection<T>)"), result.candidateMethods());
        assertThrows(UnsupportedOperationException.class, () -> result.candidateMethods().add("mutable"));
        assertEquals("read", source.resolve("selectById", 1).orElseThrow().operation());
    }

    @Test void fullSignaturesKeepNestedGenericsQualifiedNamesArraysAndVarargs() throws Exception {
        Fixture source = fixture("""
                int update(java.util.Map<String, java.util.List<? extends T>> entries, String[] tags);
                int update(java.util.List<T> entries, String... tags);
                """);
        assertEquals(List.of(BASE + "#update(java.util.List<T>,java.lang.String...)",
                BASE + "#update(java.util.Map<java.lang.String, java.util.List<? extends T>>,java.lang.String[])"),
                source.resolve("update", 2).orElseThrow().candidateMethods());
    }

    @Test void projectOverrideIsNotHiddenByLibraryDeclaration() throws Exception {
        Fixture source = fixture("int update(T entity);", """
                public interface M extends com.baomidou.mybatisplus.core.mapper.BaseMapper<Entity> {
                    int update(Entity entity);
                }
                """, Map.of());
        assertTrue(source.resolve("update", 1).isEmpty(), "Both same-signature declarations must be inspected");
    }

    @Test void projectOverloadRejectsOnlyWhenArityCompatible() throws Exception {
        Fixture source = fixture("int update(T entity);", """
                public interface M extends com.baomidou.mybatisplus.core.mapper.BaseMapper<Entity> {
                    int update(Entity entity, int mode);
                }
                """, Map.of());
        assertTrue(source.resolve("update", 1).isPresent());
        assertTrue(source.resolve("update", 2).isEmpty());
    }

    @Test void fixedArityAndVarargsIncludeZeroAndExpandedArguments() throws Exception {
        Fixture source = fixture("""
                int delete();
                int delete(long id);
                int delete(String prefix, T... entities);
                """);
        assertEquals(List.of(BASE + "#delete()"), source.resolve("delete", 0).orElseThrow().candidateMethods());
        assertEquals(List.of(BASE + "#delete(java.lang.String,T...)", BASE + "#delete(long)"),
                source.resolve("delete", 1).orElseThrow().candidateMethods());
        assertEquals(List.of(BASE + "#delete(java.lang.String,T...)"),
                source.resolve("delete", 4).orElseThrow().candidateMethods());
        assertTrue(source.resolve("delete", -1).isEmpty());
        Fixture fixed = fixture("int insert(T entity, int mode);");
        assertTrue(fixed.resolve("insert", 1).isEmpty());
        assertTrue(fixed.resolve("insert", 3).isEmpty());
        assertTrue(fixed.resolve("missing", 2).isEmpty());
    }

    @Test void projectVarargsCandidateRejectsAtMinimumAndExpandedArity() throws Exception {
        Fixture source = fixture("int update(T... entities);", """
                public interface M extends com.baomidou.mybatisplus.core.mapper.BaseMapper<Entity> {
                    int update(String prefix, Entity... entities);
                }
                """, Map.of());
        assertTrue(source.resolve("update", 0).isPresent());
        assertTrue(source.resolve("update", 1).isEmpty());
        assertTrue(source.resolve("update", 5).isEmpty());
    }

    @Test void sourceBaseMapperXIsProvenThroughCustomIntermediateAndDiamondIsComplete() throws Exception {
        Fixture source = fixture("int update(T entity);", """
                public interface M extends demo.Left<Entity>, demo.Right<Entity> {}
                """, Map.of(
                BASE_X, "package framework; public interface BaseMapperX<T> extends demo.Bridge<T> { int update(java.util.List<T> rows); }",
                "demo.Bridge", "package demo; public interface Bridge<T> extends " + BASE + "<T> {}",
                "demo.Left", "package demo; public interface Left<T> extends framework.BaseMapperX<T> {}",
                "demo.Right", "package demo; public interface Right<T> extends framework.BaseMapperX<T> {}"));
        assertEquals(List.of(BASE + "#update(T)", BASE_X + "#update(java.util.List<T>)"),
                source.resolve("update", 1).orElseThrow().candidateMethods());
    }

    @Test void anySourceGenericMapperExtensionIsProvenWithoutSpecialNaming() throws Exception {
        Fixture source = fixture("int update(T entity);", "public interface M extends demo.Bridge<Entity> {}", Map.of(
                "demo.Bridge", "package demo; public interface Bridge<T> extends " + BASE + "<T> { int update(T value); }"));
        assertEquals(List.of(BASE + "#update(T)", "demo.Bridge#update(T)"), source.resolve("update", 1).orElseThrow().candidateMethods());
    }

    @Test void allSourceGenericIntermediateDeclarationsRemainInTheProof() throws Exception {
        Fixture source = fixture("int update(T entity);", "public interface M extends framework.BaseMapperX<Entity> {}", Map.of(
                BASE_X, "package framework; public interface BaseMapperX<T> extends demo.Bridge<T> { int update(T value); }",
                "demo.Bridge", "package demo; public interface Bridge<T> extends " + BASE + "<T> { int update(T value); }"));
        assertEquals(3, source.resolve("update", 1).orElseThrow().candidateMethods().size(), "getAllMethods must not suppress any generic source declaration");
    }

    @Test void nonGenericProjectIntermediateStillCannotImpersonateLibraryContracts() throws Exception {
        Fixture source = fixture("int update(T entity);", "public interface M extends demo.Bridge {}", Map.of(
                "demo.Bridge", "package demo; public interface Bridge extends " + BASE + "<Entity> { int update(Entity value); }"));
        assertTrue(source.resolve("update", 1).isEmpty());
    }

    @Test void unknownAncestorFailsClosedEvenBesideCompleteBaseMapperBranch() throws Exception {
        Fixture direct = fixture("int update(T entity);", "public interface M extends " + BASE
                + "<Entity>, missing.Unknown<Entity> {}", Map.of());
        assertTrue(direct.resolve("update", 1).isEmpty());
        Fixture intermediate = fixture("int update(T entity);", "public interface M extends framework.BaseMapperX<Entity> {}", Map.of(
                BASE_X, "package framework; public interface BaseMapperX<T> extends " + BASE + "<T>, missing.Unknown<T> {}"));
        assertTrue(intermediate.resolve("update", 1).isEmpty());
    }

    @Test void inconsistentGenericDiamondAndCyclicHierarchyFailClosed() throws Exception {
        Fixture conflict = fixture("int update(T entity);", "public interface M extends demo.Left, demo.Right {}", Map.of(
                "demo.Left", "package demo; public interface Left extends " + BASE + "<Entity> {}",
                "demo.Right", "package demo; public interface Right extends " + BASE + "<String> {}"));
        assertTrue(conflict.resolve("update", 1).isEmpty());
        Fixture cycle = fixture("int update(T entity);", "public interface M extends demo.Bridge, " + BASE + "<Entity> {}", Map.of(
                "demo.Bridge", "package demo; public interface Bridge extends M {}"));
        assertTrue(cycle.resolve("update", 1).isEmpty());
    }

    @Test void duplicateSourceAtAnyHierarchyLevelFailsClosed() throws Exception {
        Fixture source = fixture("int update(T entity);", "public interface M extends framework.BaseMapperX<Entity> {}", Map.of(
                BASE_X, "package framework; public interface BaseMapperX<T> extends demo.Bridge<T> {}",
                "demo.Bridge", "package demo; public interface Bridge<T> extends " + BASE + "<T> {}"));
        for (String duplicate : List.of(MAPPER, BASE_X, "demo.Bridge", BASE)) {
            assertTrue(source.resolve("update", 1, Set.of(duplicate)).isEmpty(), duplicate);
        }
    }

    @Test void baseMapperXNameAloneIsInsufficientAndSourceProofIsRequired() throws Exception {
        Fixture fake = fixture("int update(T entity);", "public interface M extends " + BASE
                + "<Entity>, framework.BaseMapperX<Entity> {}", Map.of(
                BASE_X, "package framework; public interface BaseMapperX<T> { int update(java.util.List<T> rows); }"));
        assertTrue(fake.resolve("update", 1).isEmpty());
        Fixture source = fixture("int update(T entity);", "public interface M extends framework.BaseMapperX<Entity> {}", Map.of(
                BASE_X, "package framework; public interface BaseMapperX<T> extends " + BASE + "<T> { int update(java.util.List<T> rows); }"));
        Map<String, TypeDeclaration<?>> withoutSourceProof = new HashMap<>(source.sources());
        withoutSourceProof.remove(BASE_X);
        assertTrue(new OverloadIndependentMapperAccess(withoutSourceProof, Set.of())
                .resolve(source.receiver(), "update", 1).isEmpty());
    }

    @Test void receiverOwnBaseMapperXDeclarationsAreNotLibraryCandidates() throws Exception {
        Fixture source = fixture("int update(T entity);", "public interface M extends framework.BaseMapperX<Entity> {}", Map.of(
                BASE_X, "package framework; public interface BaseMapperX<T> extends " + BASE + "<T> { int update(java.util.List<T> rows); }"));
        var baseReceiver = new ReferenceTypeImpl(source.sources().get(BASE_X).resolve());
        assertTrue(new OverloadIndependentMapperAccess(source.sources(), Set.of()).resolve(baseReceiver, "update", 1).isEmpty());
    }

    @Test void unknownOperationAndUnresolvedCandidateParameterFailClosed() throws Exception {
        assertTrue(fixture("int save(T entity);").resolve("save", 1).isEmpty());
        assertTrue(fixture("int update(missing.Unknown value);").resolve("update", 1).isEmpty());
    }

    @Test void commonOperationRejectsArtificialMixedUnknownAndEmptyCandidateSets() {
        // A real same-name set cannot mix select/read and update/write under prefix classification.
        assertEquals(Optional.of("write"), OverloadIndependentMapperAccess.commonOperation(List.of("write", "write")));
        assertEquals(Optional.of("read"), OverloadIndependentMapperAccess.commonOperation(List.of("read", "read")));
        assertTrue(OverloadIndependentMapperAccess.commonOperation(List.of("read", "write")).isEmpty());
        assertTrue(OverloadIndependentMapperAccess.commonOperation(List.of("write", "read")).isEmpty());
        assertTrue(OverloadIndependentMapperAccess.commonOperation(List.of("write", "unknown")).isEmpty());
        assertTrue(OverloadIndependentMapperAccess.commonOperation(List.of("unknown")).isEmpty());
        assertTrue(OverloadIndependentMapperAccess.commonOperation(List.of()).isEmpty());
    }
}
