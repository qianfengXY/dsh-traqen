package io.traqen.javaindex;

import com.github.javaparser.JavaParser;
import com.github.javaparser.ParserConfiguration;
import com.github.javaparser.ast.CompilationUnit;
import com.github.javaparser.ast.body.TypeDeclaration;
import com.github.javaparser.ast.expr.*;
import com.github.javaparser.resolution.MethodUsage;
import com.github.javaparser.symbolsolver.JavaSymbolSolver;
import com.github.javaparser.symbolsolver.javaparsermodel.JavaParserFactory;
import com.github.javaparser.symbolsolver.resolution.typesolvers.*;
import java.nio.file.Files;
import java.nio.file.Path;
import java.util.*;
import java.util.function.Function;
import org.junit.jupiter.api.Test;
import org.junit.jupiter.api.io.TempDir;
import org.junit.jupiter.params.ParameterizedTest;
import org.junit.jupiter.params.provider.CsvSource;
import static org.junit.jupiter.api.Assertions.*;

/** Model-only fixtures; no corpus edits, production analyzer changes, or compiled fixture classes. */
class LombokLogModelTest {
    @TempDir Path temporary;
    private static final LombokLogModel.Settings DEFAULTS = new LombokLogModel.Settings("log", true);
    private static final String LOGGER = "package org.slf4j; public interface Logger {"
            + " void info(String value); void info(String value, Object argument); void info(int first, int second); }";

    @ParameterizedTest
    @CsvSource({
            "lombok.extern.slf4j.Slf4j, org.slf4j.Logger",
            "lombok.extern.slf4j.XSlf4j, org.slf4j.ext.XLogger",
            "lombok.extern.java.Log, java.util.logging.Logger",
            "lombok.extern.log4j.Log4j, org.apache.log4j.Logger",
            "lombok.extern.log4j.Log4j2, org.apache.logging.log4j.Logger",
            "lombok.extern.apachecommons.CommonsLog, org.apache.commons.logging.Log",
            "lombok.extern.jbosslog.JBossLog, org.jboss.logging.Logger",
            "lombok.extern.flogger.Flogger, com.google.common.flogger.FluentLogger"
    })
    void exactOfficialMappingsWithoutNeedingLombokJar(String annotation, String logger) throws Exception {
        int split = logger.lastIndexOf('.');
        Map<String, String> libraries = logger.startsWith("java.") ? Map.of() : Map.of(logger.replace('.', '/') + ".java",
                "package " + logger.substring(0, split) + "; public class " + logger.substring(split + 1) + " {}");
        Fixture f = fixture("package demo; import " + annotation + "; @" + annotation.substring(annotation.lastIndexOf('.') + 1)
                + " class Owner { void work() { log.info(\"mapped\"); } }", libraries);
        assertEquals(logger, f.type("mapped", owner -> DEFAULTS).orElseThrow());
        assertEquals(logger, LombokLogModel.loggerTypeName(f.owner("mapped")).orElseThrow());
        assertTrue(LombokLogModel.isLoggingLibraryType(logger));
        String before = f.unit.toString();
        f.type("mapped", owner -> DEFAULTS);
        assertEquals(before, f.unit.toString(), "Model never injects a fake field or mutates the AST");
    }

    @Test
    void absentLibraryIsNotInventedAndNoAnnotationDoesNotImplyLogger() throws Exception {
        Fixture missing = fixture("package demo; @lombok.extern.slf4j.Slf4j class Owner { void work(){ log.info(\"missing\"); } }", Map.of());
        assertTrue(missing.type("missing", owner -> DEFAULTS).isEmpty());
        Fixture ordinary = fixture("package demo; class Owner { void work(){ log.info(\"ordinary\"); } }", Map.of("org/slf4j/Logger.java", LOGGER));
        assertTrue(ordinary.type("ordinary", owner -> DEFAULTS).isEmpty());
    }

    @Test
    void annotationIdentityRejectsNamesakesWildcardsAndConflictingAnnotations() throws Exception {
        for (String prefix : List.of(
                "import other.Slf4j; @Slf4j",
                "import lombok.extern.slf4j.*; @Slf4j",
                "@Slf4j",
                "@lombok.extern.slf4j.Slf4j @lombok.extern.java.Log",
                "@lombok.extern.slf4j.Slf4j @lombok.CustomLog")) {
            Fixture f = fixture("package demo; " + prefix + " class Owner { void work(){ log.info(\"rejected\"); } }",
                    Map.of("org/slf4j/Logger.java", LOGGER, "other/Slf4j.java", "package other; public @interface Slf4j {}"));
            assertTrue(f.type("rejected", owner -> DEFAULTS).isEmpty(), prefix);
        }
        Fixture shadow = fixture("package demo; import lombok.extern.slf4j.Slf4j; @interface Slf4j {} @Slf4j class Owner { void work(){ log.info(\"shadow\"); } }",
                Map.of("org/slf4j/Logger.java", LOGGER));
        assertTrue(shadow.type("shadow", owner -> DEFAULTS).isEmpty());
        Fixture qualified = fixture("package demo; @lombok.extern.slf4j.Slf4j class Owner { void work(){ log.info(\"qualified\"); } }",
                Map.of("org/slf4j/Logger.java", LOGGER));
        assertEquals("org.slf4j.Logger", qualified.type("qualified", owner -> DEFAULTS).orElseThrow());
        Fixture ambiguousInner = fixture("package demo; @lombok.extern.slf4j.Slf4j class Outer { @lombok.extern.slf4j.Slf4j @lombok.extern.java.Log class Inner { void work(){ log.info(\"ambiguousInner\"); } } }",
                Map.of("org/slf4j/Logger.java", LOGGER));
        assertTrue(ambiguousInner.type("ambiguousInner", owner -> DEFAULTS).isEmpty(), "Unknown inner generation cannot become a proven outer logger");
    }

    @Test
    void fieldRenameInvalidConfigurationAndExistingField() throws Exception {
        Fixture renamed = fixture("package demo; @lombok.extern.slf4j.Slf4j class Owner { void work(){ audit.info(\"yes\"); log.info(\"old\"); } }",
                Map.of("org/slf4j/Logger.java", LOGGER));
        Function<TypeDeclaration<?>, LombokLogModel.Settings> settings = owner -> new LombokLogModel.Settings("audit", true);
        assertEquals("org.slf4j.Logger", renamed.type("yes", settings).orElseThrow());
        assertTrue(renamed.type("old", settings).isEmpty());
        assertTrue(renamed.type("yes", owner -> null).isEmpty());
        for (String invalid : List.of("", "a.b", "this", "_", "1bad"))
            assertTrue(renamed.type("yes", owner -> new LombokLogModel.Settings(invalid, true)).isEmpty());
        Fixture conflict = fixture("package demo; @lombok.extern.slf4j.Slf4j class Owner { Missing log; void work(){ log.info(\"field\"); this.log.info(\"explicit\"); } }",
                Map.of("org/slf4j/Logger.java", LOGGER));
        assertTrue(LombokLogModel.declaresField(conflict.owner("field"), "log"));
        assertTrue(conflict.type("field", owner -> DEFAULTS).isEmpty());
        assertTrue(conflict.type("explicit", owner -> DEFAULTS).isEmpty());
        assertEquals("org.slf4j.Logger", LombokLogModel.loggerTypeName(conflict.owner("field")).orElseThrow(), "Identity is still available for caller-owned conflict diagnostics");
    }

    @Test
    void lexicalVariablesParametersLambdaCatchLoopsAndPatternsWinEvenWithUnknownTypes() throws Exception {
        Fixture f = fixture("""
                package demo;
                @lombok.extern.slf4j.Slf4j class Owner {
                  void parameter(Missing log) { log.info("parameter"); }
                  void local() { Missing log = null; log.info("local"); }
                  void lambda() { java.util.function.Consumer<Missing> action = (log) -> log.info("lambda"); }
                  void caught() { try {} catch (Missing log) { log.info("catch"); } }
                  void loop() { for (Missing log = null; ;) { log.info("for"); break; } }
                  void each(Missing[] values) { for (Missing log : values) log.info("each"); }
                  void resource() { try (Missing log = null) { log.info("resource"); } }
                  void pattern(Object value) { if (value instanceof String log) log.info("pattern"); }
                  void explicit(Missing log) { this.log.info("explicit"); }
                  void outside() { { Missing log = null; } log.info("outside"); }
                }
                """, Map.of("org/slf4j/Logger.java", LOGGER));
        for (String label : List.of("parameter", "local", "lambda", "catch", "for", "each", "resource", "pattern"))
            assertTrue(f.type(label, owner -> DEFAULTS).isEmpty(), label);
        assertEquals("org.slf4j.Logger", f.type("explicit", owner -> DEFAULTS).orElseThrow());
        assertEquals("org.slf4j.Logger", f.type("outside", owner -> DEFAULTS).orElseThrow());
    }

    @Test
    void instanceLoggerCannotBeUsedInStaticContextOrThroughTypeName() throws Exception {
        Fixture f = fixture("""
                package demo;
                @lombok.extern.slf4j.Slf4j class Owner {
                  void valid() { log.info("local"); this.log.info("this"); }
                  static void invalid() { log.info("static"); this.log.info("staticThis"); }
                  void named() { Owner.log.info("class"); demo.Owner.log.info("qualifiedClass"); }
                }
                """, Map.of("org/slf4j/Logger.java", LOGGER));
        Function<TypeDeclaration<?>, LombokLogModel.Settings> instance = owner -> new LombokLogModel.Settings("log", false);
        for (String label : List.of("local", "this")) assertEquals("org.slf4j.Logger", f.type(label, instance).orElseThrow());
        for (String label : List.of("static", "staticThis", "class", "qualifiedClass")) assertTrue(f.type(label, instance).isEmpty(), label);
        for (String label : List.of("local", "this", "static", "class", "qualifiedClass")) assertEquals("org.slf4j.Logger", f.type(label, owner -> DEFAULTS).orElseThrow(), label);
        assertTrue(f.type("staticThis", owner -> DEFAULTS).isEmpty());
    }

    @Test
    void lexicalOuterOwnerAndItsOwnConfigurationAreProven() throws Exception {
        Fixture f = fixture("""
                package demo;
                @lombok.extern.slf4j.Slf4j class Outer {
                  @lombok.extern.java.Log class Inner {
                    void work() {
                      audit.info("outer"); Outer.this.audit.info("qualifiedThis");
                      this.audit.info("wrongThis"); this.log.info("inner"); Outer.audit.info("wrongClass");
                    }
                  }
                  class Shadow { Missing audit; void work() { audit.info("shadow"); Outer.this.audit.info("explicitOuter"); } }
                  static class StaticInner { void work() { audit.info("staticBoundary"); Outer.this.audit.info("badThis"); } }
                }
                """, Map.of("org/slf4j/Logger.java", LOGGER));
        Function<TypeDeclaration<?>, LombokLogModel.Settings> settings = owner -> owner.getNameAsString().equals("Outer")
                ? new LombokLogModel.Settings("audit", false) : DEFAULTS;
        for (String label : List.of("outer", "qualifiedThis", "explicitOuter"))
            assertEquals("org.slf4j.Logger", f.type(label, settings).orElseThrow(), label);
        assertEquals("java.util.logging.Logger", f.type("inner", settings).orElseThrow());
        for (String label : List.of("wrongThis", "wrongClass", "shadow", "staticBoundary", "badThis"))
            assertTrue(f.type(label, settings).isEmpty(), label);
        Function<TypeDeclaration<?>, LombokLogModel.Settings> staticOuter = owner -> owner.getNameAsString().equals("Outer")
                ? new LombokLogModel.Settings("audit", true) : DEFAULTS;
        assertEquals("org.slf4j.Logger", f.type("staticBoundary", staticOuter).orElseThrow());
    }

    @Test
    void privateLoggerDoesNotBecomeOrdinaryInheritedFieldAndUnrelatedScopesAreNotGuessed() throws Exception {
        Fixture f = fixture("""
                package demo;
                @lombok.extern.slf4j.Slf4j class Parent {}
                class Child extends Parent {
                  void work() { log.info("bare"); this.log.info("this"); Child.log.info("child"); Parent.log.info("parent"); }
                }
                @lombok.extern.slf4j.Slf4j class Owner {
                  void work(Other other, Other Owner) { other.log.info("other"); Owner.log.info("nameShadow"); }
                }
                class Other {}
                """, Map.of("org/slf4j/Logger.java", LOGGER));
        for (String label : List.of("bare", "this", "child", "parent", "other", "nameShadow"))
            assertTrue(f.type(label, owner -> DEFAULTS).isEmpty(), label);
        MethodCallExpr call = f.call("bare");
        TypeDeclaration<?> unrelatedOwner = f.unit.getType(0);
        assertTrue(f.model.expressionType(call.getScope().orElseThrow(), unrelatedOwner, "log", true).isEmpty());
    }

    @Test
    void inheritedRealFieldsAndAnonymousThisCannotBeReinterpretedAsOuterLogger() throws Exception {
        Fixture f = fixture("""
                package demo;
                class Base { protected Missing log; }
                @lombok.extern.slf4j.Slf4j class Outer {
                  class Child extends Base { void work(){ log.info("inherited"); this.log.info("inheritedThis"); } }
                  void work() { Runnable r = new Runnable(){ public void run(){ log.info("anonymous"); this.log.info("anonymousThis"); } }; }
                }
                """, Map.of("org/slf4j/Logger.java", LOGGER));
        for (String label : List.of("inherited", "inheritedThis", "anonymous", "anonymousThis"))
            assertTrue(f.type(label, owner -> DEFAULTS).isEmpty(), label);
    }

    @Test
    void originalSolverStillChecksMethodNameArityOverloadAndArgumentType() throws Exception {
        Fixture f = fixture("""
                package demo;
                @lombok.extern.slf4j.Slf4j class Owner {
                  void work() {
                    log.info("one"); log.info("two", 1); log.info("three", 1, 2);
                    log.missing("missing"); log.info(3); log.info(); log.info(1, 2);
                  }
                }
                """, Map.of("org/slf4j/Logger.java", LOGGER));
        List<MethodCallExpr> calls = f.unit.findAll(MethodCallExpr.class);
        assertTrue(resolveWithProvenScope(f, calls.get(0)).isPresent());
        assertTrue(resolveWithProvenScope(f, calls.get(1)).isPresent());
        for (int index : List.of(2, 3, 4, 5)) assertTrue(resolveWithProvenScope(f, calls.get(index)).isEmpty(), calls.get(index).toString());
        MethodUsage intOverload = resolveWithProvenScope(f, calls.get(6)).orElseThrow();
        assertEquals("int", intOverload.getParamType(0).describe());
        assertTrue(LombokLogModel.isLoggingLibraryType(intOverload.declaringType().getQualifiedName()),
                "Even a source-stub declaration is a logging library, not a project node");
        assertFalse(LombokLogModel.isLoggingLibraryType("demo.Logger"));
    }

    private Optional<MethodUsage> resolveWithProvenScope(Fixture f, MethodCallExpr call) {
        TypeDeclaration<?> owner = call.findAncestor(TypeDeclaration.class).orElseThrow();
        var type = f.model.expressionType(call.getScope().orElseThrow(), owner, "log", true);
        if (type.isEmpty()) return Optional.empty();
        MethodCallExpr probe = call.clone();
        probe.setScope(new EnclosedExpr(new CastExpr(new JavaParser().parseType(type.get().describe()).getResult().orElseThrow(), new NullLiteralExpr())));
        probe.setParentNode(call.getParentNode().orElseThrow());
        try {
            // JavaParser 3.26.3 normalizes argument types in-place (List.set).
            // Match the production adapter's mutable list, not Stream.toList().
            return JavaParserFactory.getContext(probe, f.solver).solveMethodAsUsage(call.getNameAsString(),
                    new ArrayList<>(call.getArguments().stream().map(Expression::calculateResolvedType).toList()));
        } catch (RuntimeException | StackOverflowError ignored) { return Optional.empty(); }
        finally { probe.setParentNode(null); }
    }

    private Fixture fixture(String source, Map<String, String> libraries) throws Exception {
        Path root = Files.createTempDirectory(temporary, "log-model-");
        for (Map.Entry<String, String> library : libraries.entrySet()) {
            Path file = root.resolve(library.getKey());
            Files.createDirectories(file.getParent());
            Files.writeString(file, library.getValue());
        }
        Path file = root.resolve("demo/Owner.java");
        Files.createDirectories(file.getParent());
        Files.writeString(file, source);
        CombinedTypeSolver solver = new CombinedTypeSolver(new ReflectionTypeSolver(true));
        ParserConfiguration config = new ParserConfiguration().setLanguageLevel(ParserConfiguration.LanguageLevel.JAVA_17)
                .setSymbolResolver(new JavaSymbolSolver(solver));
        solver.add(new JavaParserTypeSolver(root, config));
        CompilationUnit unit = new JavaParser(config).parse(file).getResult().orElseThrow();
        return new Fixture(unit, solver, new LombokLogModel(solver));
    }

    private record Fixture(CompilationUnit unit, CombinedTypeSolver solver, LombokLogModel model) {
        MethodCallExpr call(String label) {
            return unit.findAll(MethodCallExpr.class).stream().filter(call -> !call.getArguments().isEmpty()
                    && call.getArgument(0) instanceof StringLiteralExpr text && text.asString().equals(label)).findFirst().orElseThrow();
        }
        TypeDeclaration<?> owner(String label) { return call(label).findAncestor(TypeDeclaration.class).orElseThrow(); }
        Optional<String> type(String label, Function<TypeDeclaration<?>, LombokLogModel.Settings> settings) {
            MethodCallExpr call = call(label);
            return model.expressionType(call.getScope().orElseThrow(), owner(label), settings).map(type -> type.asReferenceType().getQualifiedName());
        }
    }
}
