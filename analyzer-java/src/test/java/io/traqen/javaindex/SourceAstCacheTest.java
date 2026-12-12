package io.traqen.javaindex;

import com.github.javaparser.JavaParser;
import com.github.javaparser.ParserConfiguration;
import com.github.javaparser.ast.CompilationUnit;
import com.github.javaparser.resolution.cache.Cache;
import com.github.javaparser.symbolsolver.resolution.typesolvers.JavaParserTypeSolver;
import java.lang.reflect.Field;
import java.nio.file.Files;
import java.nio.file.Path;
import java.util.Optional;
import org.junit.jupiter.api.Test;
import org.junit.jupiter.api.io.TempDir;
import static org.junit.jupiter.api.Assertions.*;

class SourceAstCacheTest {
    @TempDir Path temporary;

    private ParserConfiguration configuration() {
        return new ParserConfiguration().setLanguageLevel(ParserConfiguration.LanguageLevel.JAVA_21);
    }

    private Path source(Path root, String relative, String text) throws Exception {
        Path file = root.resolve(relative);
        Files.createDirectories(file.getParent());
        Files.writeString(file, text);
        return file;
    }

    private CompilationUnit parse(Path file) throws Exception {
        var result = new JavaParser(configuration()).parse(file);
        assertTrue(result.isSuccessful(), () -> result.getProblems().toString());
        return result.getResult().orElseThrow();
    }

    private CompilationUnit solvedUnit(JavaParserTypeSolver solver, String name) {
        var result = solver.tryToSolveType(name);
        assertTrue(result.isSolved(), name);
        return result.getCorrespondingDeclaration().toAst().orElseThrow()
                .findCompilationUnit().orElseThrow();
    }

    @SuppressWarnings("unchecked")
    private <K, V> Cache<K, V> cache(Object owner, String name) throws Exception {
        Field field = owner.getClass().getDeclaredField(name);
        field.setAccessible(true);
        return (Cache<K, V>) field.get(owner);
    }

    @Test void originalAstIsSharedAcrossSolversDespiteFileChanges() throws Exception {
        Path file = source(temporary, "p/Model.java", "package p; public class Model { int original; }");
        CompilationUnit original = parse(file);
        SourceAstCache shared = new SourceAstCache();
        shared.pin(file, original);
        JavaParserTypeSolver first = shared.solver(temporary, configuration());
        JavaParserTypeSolver second = shared.solver(temporary, configuration());
        assertSame(original, solvedUnit(first, "p.Model"));
        assertSame(original.getType(0), first.tryToSolveType("p.Model")
                .getCorrespondingDeclaration().toAst().orElseThrow());
        Files.writeString(file, "package p; public class Model { int changed; }");
        assertSame(original, solvedUnit(second, "p.Model"));
        // Fresh name discovery still observes a removed file; pinning must not widen
        // JavaParserTypeSolver's discovery rules or resurrect missing source paths.
        Files.delete(file);
        assertFalse(shared.solver(temporary, configuration()).tryToSolveType("p.Model").isSolved());
    }

    @Test void directoryFallbackUsesOriginalAstForSecondaryType() throws Exception {
        Path file = source(temporary, "p/Container.java", "package p; class Container {} class Secondary {}");
        CompilationUnit original = parse(file);
        SourceAstCache shared = new SourceAstCache();
        shared.pin(file, original);
        assertSame(original, solvedUnit(shared.solver(temporary, configuration()), "p.Secondary"));
    }

    @Test void qualifiedNamesNeverLeakAcrossRoots() throws Exception {
        Path left = temporary.resolve("left"), right = temporary.resolve("right");
        CompilationUnit a = parse(source(left, "p/Same.java", "package p; public class Same { int left; }"));
        Path rightFile = source(right, "p/Same.java", "package p; public class Same { int right; }");
        CompilationUnit b = parse(rightFile);
        SourceAstCache shared = new SourceAstCache();
        shared.pin(left.resolve("p/Same.java"), a);
        shared.pin(rightFile, b);
        JavaParserTypeSolver leftSolver = shared.solver(left, configuration());
        JavaParserTypeSolver rightSolver = shared.solver(right, configuration());
        assertSame(a, solvedUnit(leftSolver, "p.Same"));
        assertSame(b, solvedUnit(rightSolver, "p.Same"));
        assertNotSame(cache(leftSolver, "foundTypes"), cache(rightSolver, "foundTypes"));
        assertNotSame(cache(leftSolver, "parsedDirectories"), cache(rightSolver, "parsedDirectories"));
        assertSame(cache(leftSolver, "parsedFiles"), cache(rightSolver, "parsedFiles"));
    }

    @Test void successfulFreshRegistrationReusesEarlySolverWarmIdentity() throws Exception {
        Path file = source(temporary, "Plain.java", "public class Plain {}");
        SourceAstCache shared = new SourceAstCache();
        JavaParserTypeSolver first = shared.solver(temporary, configuration());
        CompilationUnit cached = solvedUnit(first, "Plain");
        CompilationUnit fresh = parse(file); // Production must still require a successful fresh parse.
        assertNotSame(cached, fresh);
        assertSame(cached, shared.pin(file, fresh));
        assertSame(cached, solvedUnit(first, "Plain")); // Existing foundTypes must keep this identity.
        assertSame(cached, solvedUnit(shared.solver(temporary, configuration()), "Plain"));
        assertThrows(IllegalStateException.class, () -> shared.pin(file, fresh)); // Already pinned is strict.
        assertSame(cached, shared.pin(file, cached));
    }

    @Test void earlyDirectoryFallbackAndFoundTypeKeepCanonicalWarmUnit() throws Exception {
        Path file = source(temporary, "p/Container.java", "package p; class Container {} class Secondary {}");
        SourceAstCache shared = new SourceAstCache();
        JavaParserTypeSolver solver = shared.solver(temporary, configuration());
        CompilationUnit warm = solvedUnit(solver, "p.Secondary");
        CompilationUnit canonical = shared.pin(file, parse(file));
        assertSame(warm, canonical);
        assertSame(canonical, solvedUnit(solver, "p.Container"));
        assertSame(canonical, solvedUnit(solver, "p.Secondary"));
        assertSame(canonical, solvedUnit(shared.solver(temporary, configuration()), "p.Secondary"));
    }

    @Test void warmStructureChangeFailsWithoutReplacingAnySolverReferences() throws Exception {
        Path file = source(temporary, "Plain.java", "class Plain { int original; }");
        SourceAstCache shared = new SourceAstCache();
        JavaParserTypeSolver solver = shared.solver(temporary, configuration());
        CompilationUnit warm = solvedUnit(solver, "Plain");
        Files.writeString(file, "class Plain { int changed; }");
        IllegalStateException error = assertThrows(IllegalStateException.class, () -> shared.pin(file, parse(file)));
        assertFalse(error.getMessage().contains("int changed"));
        assertSame(warm, solvedUnit(solver, "Plain"));
        Cache<Path, Optional<CompilationUnit>> files = cache(shared, "parsedFiles");
        assertSame(warm, files.get(file).orElseThrow().orElseThrow());
    }

    @Test void warmWhitespaceOnlyRangeChangeCannotBorrowOldEvidence() throws Exception {
        Path file = source(temporary, "Plain.java", "class Plain {\n int value;\n}");
        SourceAstCache shared = new SourceAstCache();
        CompilationUnit warm = solvedUnit(shared.solver(temporary, configuration()), "Plain");
        Files.writeString(file, "class Plain {\n\n int value;\n}");
        CompilationUnit fresh = parse(file);
        assertEquals(warm, fresh); // Structural equality is insufficient for source evidence.
        assertNotEquals(warm.getType(0).getFieldByName("value").orElseThrow().getRange(),
                fresh.getType(0).getFieldByName("value").orElseThrow().getRange());
        assertThrows(IllegalStateException.class, () -> shared.pin(file, fresh));
    }

    @Test void childRangeMismatchIsRejectedEvenWhenRootAndTokensMatch() throws Exception {
        Path file = source(temporary, "Plain.java", "class Plain { int value; }");
        SourceAstCache shared = new SourceAstCache();
        CompilationUnit warm = solvedUnit(shared.solver(temporary, configuration()), "Plain");
        CompilationUnit fresh = parse(file);
        fresh.getType(0).getFieldByName("value").orElseThrow()
                .setRange(new com.github.javaparser.Range(
                        new com.github.javaparser.Position(2, 1), new com.github.javaparser.Position(2, 10)));
        assertEquals(warm.getRange(), fresh.getRange());
        assertEquals(warm.getTokenRange().orElseThrow().toString(), fresh.getTokenRange().orElseThrow().toString());
        assertThrows(IllegalStateException.class, () -> shared.pin(file, fresh));
    }

    @Test void storageMismatchCannotBorrowAnOtherwiseEqualWarmUnit() throws Exception {
        Path file = source(temporary, "Plain.java", "class Plain {}");
        SourceAstCache shared = new SourceAstCache();
        solvedUnit(shared.solver(temporary, configuration()), "Plain");
        CompilationUnit fresh = parse(file);
        fresh.setStorage(temporary.resolve("Elsewhere.java"));
        assertThrows(IllegalStateException.class, () -> shared.pin(file, fresh));
    }

    @Test void recoveredPartialAstIsNotPromotedWhenFreshSuccessfulSourceDiffers() throws Exception {
        Path file = source(temporary, "Plain.java", "class Plain { void broken( }");
        var partial = new JavaParser(configuration()).parse(file);
        assertFalse(partial.isSuccessful());
        CompilationUnit recovered = partial.getResult().orElseThrow();
        SourceAstCache shared = new SourceAstCache();
        Cache<Path, Optional<CompilationUnit>> files = cache(shared, "parsedFiles");
        files.put(file, Optional.of(recovered)); // Solver file cache admits partial results.
        Files.writeString(file, "class Plain { void fixed() {} }");
        CompilationUnit successful = parse(file);
        assertThrows(IllegalStateException.class, () -> shared.pin(file, successful));
        assertSame(recovered, files.get(file).orElseThrow().orElseThrow());
    }

    @Test void noWarmUnitReturnsTheFreshSuccessfulUnit() throws Exception {
        Path file = source(temporary, "Plain.java", "class Plain {}");
        SourceAstCache shared = new SourceAstCache();
        CompilationUnit fresh = parse(file);
        assertSame(fresh, shared.pin(file, fresh));
    }

    @Test void pathsNormalizeAndConflictingPinsFailWithoutReplacement() throws Exception {
        Path file = source(temporary, "p/Model.java", "package p; class Model {}");
        CompilationUnit original = parse(file);
        SourceAstCache shared = new SourceAstCache();
        Path alias = temporary.resolve("p/../p/./Model.java");
        Path relative = Path.of("").toAbsolutePath().relativize(file.toAbsolutePath());
        shared.pin(alias, original);
        shared.pin(relative, original);
        assertThrows(IllegalStateException.class, () -> shared.pin(file, parse(file)));
        Cache<Path, Optional<CompilationUnit>> files = cache(shared, "parsedFiles");
        assertEquals(1, files.size());
        assertSame(original, files.get(relative).orElseThrow().orElseThrow());
        assertSame(original, solvedUnit(shared.solver(temporary.resolve("p/.."), configuration()), "p.Model"));
    }

    @Test void missingQueriesAreBoundedAndDoNotEvictPins() throws Exception {
        Path file = source(temporary, "Kept.java", "class Kept {}");
        CompilationUnit original = parse(file);
        SourceAstCache shared = new SourceAstCache();
        shared.pin(file, original);
        JavaParserTypeSolver solver = shared.solver(temporary, configuration());
        for (int i = 0; i < 1024; i++) assertFalse(solver.tryToSolveType("missing" + i + ".Absent").isSolved());
        Cache<Path, Optional<CompilationUnit>> files = cache(shared, "parsedFiles");
        assertTrue(files.size() <= 257, "one pin plus at most 256 other file entries");
        assertTrue(cache(solver, "parsedDirectories").size() <= 128);
        assertTrue(cache(solver, "foundTypes").size() <= 256);
        assertSame(original, files.get(file).orElseThrow().orElseThrow());
        assertSame(original, solvedUnit(solver, "Kept"));
    }

    @Test void cacheContractDistinguishesAbsentAndNegativeAndAllowsExplicitInvalidation() throws Exception {
        SourceAstCache shared = new SourceAstCache();
        Cache<Path, Optional<CompilationUnit>> files = cache(shared, "parsedFiles");
        Path file = temporary.resolve("Model.java"), alias = temporary.resolve("x/../Model.java");
        assertTrue(files.isEmpty());
        assertTrue(files.get(file).isEmpty());
        files.put(alias, Optional.empty());
        assertTrue(files.contains(file));
        assertEquals(Optional.of(Optional.empty()), files.get(file));
        assertEquals(1, files.size());
        CompilationUnit unit = new CompilationUnit();
        shared.pin(file, unit); // A negative entry can be promoted before any solver lookup.
        assertEquals(1, files.size());
        assertSame(unit, files.get(alias).orElseThrow().orElseThrow());
        CompilationUnit replacement = new CompilationUnit();
        files.put(file, Optional.of(replacement)); // Cache.put retains its replacement contract.
        assertSame(replacement, files.get(alias).orElseThrow().orElseThrow());
        files.remove(alias);
        assertFalse(files.contains(file));
        assertTrue(files.isEmpty());
        shared.pin(file, unit);
        files.put(temporary.resolve("missing.java"), Optional.empty());
        files.removeAll();
        assertTrue(files.isEmpty());
        assertEquals(0, files.size());
        assertFalse(files.contains(file));
        assertNotNull(files.stats()); // Delegate-only stats, not a fabricated total over pin hits.
    }

    @Test void allNonPinEntriesAreBoundedIncludingPositiveAndEmptyResults() throws Exception {
        SourceAstCache shared = new SourceAstCache();
        Cache<Path, Optional<CompilationUnit>> files = cache(shared, "parsedFiles");
        for (int i = 0; i < 1024; i++) {
            files.put(temporary.resolve("Extra" + i + ".java"),
                    i % 2 == 0 ? Optional.of(new CompilationUnit()) : Optional.empty());
        }
        assertTrue(files.size() <= 256);
        for (int i = 0; i < 300; i++) shared.pin(temporary.resolve("Pin" + i + ".java"), new CompilationUnit());
        assertTrue(files.size() <= 556);
        for (int i = 0; i < 300; i++) assertTrue(files.get(temporary.resolve("Pin" + i + ".java")).isPresent());
    }
}
