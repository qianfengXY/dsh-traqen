package io.traqen.javaindex;

import com.fasterxml.jackson.databind.JsonNode;
import com.fasterxml.jackson.databind.ObjectMapper;
import com.github.javaparser.JavaParser;
import com.github.javaparser.ParserConfiguration;
import com.github.javaparser.ast.body.MethodDeclaration;
import com.github.javaparser.ast.body.RecordDeclaration;
import com.github.javaparser.ast.body.TypeDeclaration;
import com.github.javaparser.resolution.declarations.ResolvedMethodDeclaration;
import com.github.javaparser.resolution.logic.MethodResolutionLogic;
import com.github.javaparser.symbolsolver.JavaSymbolSolver;
import com.github.javaparser.symbolsolver.resolution.typesolvers.CombinedTypeSolver;
import com.github.javaparser.symbolsolver.resolution.typesolvers.JavaParserTypeSolver;
import com.github.javaparser.symbolsolver.resolution.typesolvers.ReflectionTypeSolver;
import java.lang.reflect.Field;
import java.lang.reflect.Method;
import java.nio.file.Files;
import java.nio.file.Path;
import java.util.List;
import java.util.Set;
import java.util.stream.Collectors;
import org.junit.jupiter.api.Test;
import org.junit.jupiter.api.io.TempDir;
import static org.junit.jupiter.api.Assertions.*;

/** Own source-only fixtures; no fixture is compiled/executed and no model is used. */
class SourceRecordAccessorsTest {
    @TempDir Path temporary;
    private int sequence;
    private record Fixture(Path root, CombinedTypeSolver solver, RecordDeclaration record) { }

    private Fixture fixture(String declaration) throws Exception {
        Path root = temporary.resolve("case-" + sequence++);
        Path directory = root.resolve("src/main/java/demo");
        Files.createDirectories(directory);
        Path file = directory.resolve("R.java");
        Files.writeString(file, "package demo;\n" + declaration + "\n");
        CombinedTypeSolver solver = new CombinedTypeSolver(new ReflectionTypeSolver(true));
        ParserConfiguration config = new ParserConfiguration()
                .setLanguageLevel(ParserConfiguration.LanguageLevel.JAVA_21)
                .setSymbolResolver(new JavaSymbolSolver(solver));
        solver.add(new JavaParserTypeSolver(root.resolve("src/main/java"), config));
        var unit = new JavaParser(config).parse(file).getResult().orElseThrow();
        // Negative semantic controls still need a resolver even if JavaParser's
        // success-only postprocessor rejected the invalid accessor modifiers.
        unit.setData(com.github.javaparser.ast.Node.SYMBOL_RESOLVER_KEY, new JavaSymbolSolver(solver));
        RecordDeclaration record = unit.findFirst(RecordDeclaration.class).orElseThrow();
        return new Fixture(root.toRealPath(), solver, record);
    }

    private static ResolvedMethodDeclaration implicit(Fixture fixture, String name) {
        // Invalid-signature controls may be parser-rejected before the resolver
        // postprocessor. Construct the real dependency wrapper explicitly there.
        return new com.github.javaparser.symbolsolver.javaparsermodel.declarations.JavaParserRecordDeclaration(
                fixture.record, fixture.solver).getDeclaredMethods().stream()
                .filter(m -> m.getName().equals(name) && m.getNumberOfParams() == 0)
                .filter(m -> m.toAst().orElse(null) instanceof RecordDeclaration).findFirst().orElseThrow();
    }

    private static Object indexed(Fixture fixture) throws Exception {
        CallChainAnalyzer analyzer = new CallChainAnalyzer();
        Field root = CallChainAnalyzer.class.getDeclaredField("root");
        root.setAccessible(true); root.set(analyzer, fixture.root);
        Method index = CallChainAnalyzer.class.getDeclaredMethod("indexType", TypeDeclaration.class, String.class, String.class);
        index.setAccessible(true);
        index.invoke(analyzer, fixture.record, "demo.R", "src/main/java/demo/R.java");
        return analyzer;
    }

    private static Object mapped(Object analyzer, ResolvedMethodDeclaration declaration) throws Exception {
        Method source = CallChainAnalyzer.class.getDeclaredMethod("sourceMethod", ResolvedMethodDeclaration.class);
        source.setAccessible(true);
        return source.invoke(analyzer, declaration);
    }

    @Test void bothUpstreamWinnerOrdersMapToTheSameRealSourceDeclaration() throws Exception {
        Fixture fixture = fixture("public record R(boolean flag, int size) { public boolean flag(){return flag;} public int size(){return size;} }");
        Object analyzer = indexed(fixture);
        for (String name : List.of("flag", "size")) {
            ResolvedMethodDeclaration explicit = fixture.record.getMethodsByName(name).get(0).resolve();
            ResolvedMethodDeclaration implicit = implicit(fixture, name);
            assertEquals(explicit.getQualifiedSignature(), implicit.getQualifiedSignature());
            assertInstanceOf(MethodDeclaration.class, explicit.toAst().orElseThrow());
            assertInstanceOf(RecordDeclaration.class, implicit.toAst().orElseThrow());
            Object canonical = mapped(analyzer, explicit);
            assertNotNull(canonical);
            // Deterministically exercise both HashSet orders, not a probabilistic retry test.
            for (List<ResolvedMethodDeclaration> order : List.of(List.of(explicit, implicit), List.of(implicit, explicit))) {
                var winner = MethodResolutionLogic.findMostApplicable(order, name, List.of(), fixture.solver);
                assertTrue(winner.isSolved());
                assertSame(order.get(0), winner.getCorrespondingDeclaration(), "upstream retains the first equal signature");
                assertSame(canonical, mapped(analyzer, winner.getCorrespondingDeclaration()),
                        "both upstream representations must join the already indexed explicit accessor");
            }
        }
    }

    @Test void implicitOnlyAndOverloadOnlyNeverInventAnAccessorNode() throws Exception {
        for (String declaration : List.of("public record R(boolean flag) {}",
                "public record R(boolean flag) { public boolean flag(int ignored){return flag;} }")) {
            Fixture fixture = fixture(declaration);
            ResolvedMethodDeclaration implicit = implicit(fixture, "flag");
            assertTrue(SourceRecordAccessors.explicit(implicit, fixture.record).isEmpty());
            assertNull(mapped(indexed(fixture), implicit));
        }
    }

    @Test void invalidOrDuplicateAccessorSignaturesRemainClosed() throws Exception {
        for (String declaration : List.of(
                "public record R(boolean flag) { public static boolean flag(){return true;} }",
                "public record R(boolean flag) { private boolean flag(){return true;} }",
                "public record R(boolean flag) { public int flag(){return 1;} }",
                "public record R(boolean flag) { public <T> boolean flag(){return true;} }",
                "public record R(boolean flag) { public boolean flag() throws Exception{return true;} }",
                "public record R(boolean flag) { public boolean flag(){return true;} public boolean flag(){return false;} }")) {
            Fixture fixture = fixture(declaration);
            var declarationWrapper = implicit(fixture, "flag");
            assertTrue(SourceRecordAccessors.explicit(declarationWrapper, fixture.record).isEmpty(), declaration);
            assertNull(mapped(indexed(fixture), declarationWrapper), declaration);
        }
    }

    @Test void genericAndQualifiedSpellingKeepTheActualComponentType() throws Exception {
        for (String declaration : List.of(
                "public record R<T>(T value) { public T value(){return value;} }",
                "public record R(String value) { public java.lang.String value(){return value;} }",
                "public record R(String[] value) { public String[] value(){return value;} }")) {
            Fixture fixture = fixture(declaration);
            var implicit = implicit(fixture, "value");
            assertTrue(SourceRecordAccessors.explicit(implicit, fixture.record).isPresent());
            assertNotNull(mapped(indexed(fixture), implicit));
        }
    }

    @Test void varargsComponentsNormalizeBothWinnersToTheArrayAccessor() throws Exception {
        for (String type : List.of("String", "int", "String[]")) {
            Fixture fixture = fixture("public record R(" + type + "... values) { public " + type + "[] values(){return values;} }");
            var explicit = fixture.record.getMethodsByName("values").get(0).resolve();
            var implicit = implicit(fixture, "values");
            Object analyzer = indexed(fixture), canonical = mapped(analyzer, explicit);
            assertNotNull(canonical);
            for (List<ResolvedMethodDeclaration> order : List.of(List.of(explicit, implicit), List.of(implicit, explicit))) {
                var winner = MethodResolutionLogic.findMostApplicable(order, "values", List.of(), fixture.solver);
                assertTrue(winner.isSolved());
                assertSame(canonical, mapped(analyzer, winner.getCorrespondingDeclaration()));
            }
            // This is the canonicalization boundary, not an end-to-end support
            // claim: JavaParser 3.26.3's separate validator rejects this legal syntax.
        }
    }

    @Test void upstreamRejectedRecordSyntaxDoesNotBypassTheParseGuard() throws Exception {
        for (String declaration : List.of(
                "public record R(String... values) { public String[] values(){return values;} }",
                "public record R(int... values) { public int[] values(){return values;} }",
                "public record R(String values) { public java.lang.String values(){return values;} }")) {
            Fixture fixture = fixture(declaration);
            Files.writeString(fixture.root.resolve("src/main/java/demo/Controller.java"), """
                    package demo;
                    import org.springframework.web.bind.annotation.*;
                    @RestController public class Controller {
                        @GetMapping("/record") public Object route(R value){return value.values();}
                    }
                    """);
            JsonNode document = graph(fixture.root);
            assertTrue(java.util.stream.StreamSupport.stream(document.path("diagnostics").spliterator(), false)
                    .anyMatch(d -> d.path("code").asText().equals("JAVA_PARSE_ERROR")
                            && d.path("evidence").path("file").asText().endsWith("/R.java")));
            for (JsonNode node : document.path("nodes"))
                assertFalse(node.path("id").asText().startsWith("java:demo.R#"), "never manufacture a node from a rejected file");
        }
    }

    @Test void nestedRecordAccessorsKeepTheirQualifiedSourceOwner() throws Exception {
        Fixture outer = fixture("public record R(int value) { public record Nested(boolean flag) { public boolean flag(){return flag;} } }");
        RecordDeclaration nested = outer.record.getMembers().stream().filter(RecordDeclaration.class::isInstance)
                .map(RecordDeclaration.class::cast).findFirst().orElseThrow();
        Fixture fixture = new Fixture(outer.root, outer.solver, nested);
        var declaration = implicit(fixture, "flag");
        assertEquals("demo.R.Nested", declaration.declaringType().getQualifiedName());
        assertNotNull(mapped(indexed(outer), declaration));
    }

    @Test void sameNameAndLocationInAnUnownedFileCannotCrossTheSourceBoundary() throws Exception {
        String declaration = "public record R(boolean flag) { public boolean flag(){return flag;} }";
        Fixture owned = fixture(declaration), outside = fixture(declaration);
        assertNotEquals(owned.root, outside.root);
        assertNull(mapped(indexed(owned), implicit(outside, "flag")));
    }

    private static Object choose(Object analyzer, Fixture concrete, List<com.github.javaparser.resolution.MethodUsage> candidates) throws Exception {
        Method method = CallChainAnalyzer.class.getDeclaredMethod("mostSpecific", List.class,
                com.github.javaparser.resolution.declarations.ResolvedReferenceTypeDeclaration.class);
        method.setAccessible(true);
        return method.invoke(analyzer, candidates, concrete.record.resolve());
    }

    @Test void unownedOrDistinctCandidatesCannotBecomeACertainImplementation() throws Exception {
        String declaration = "public record R(boolean flag) { public boolean flag(){return flag;} }";
        Fixture owned = fixture(declaration), outside = fixture(declaration);
        var explicit = owned.record.getMethodsByName("flag").get(0).resolve();
        assertNull(choose(indexed(owned), owned, List.of(
                new com.github.javaparser.resolution.MethodUsage(explicit),
                new com.github.javaparser.resolution.MethodUsage(implicit(outside, "flag")))));

        Fixture duplicate = fixture("public record R(boolean flag) { public boolean flag(){return true;} public boolean flag(){return false;} }");
        var methods = duplicate.record.getMethodsByName("flag").stream()
                .map(m -> new com.github.javaparser.resolution.MethodUsage(m.resolve())).toList();
        assertEquals(2, methods.size());
        assertNull(choose(indexed(duplicate), duplicate, methods), "same signature is insufficient without the same exact source declaration");
    }

    private JsonNode graph(Path root) throws Exception {
        return new ObjectMapper().valueToTree(CallChainAnalyzer.enrich(root, List.of("src/main/java"), List.of(),
                JavaHttpAnalyzer.analyze(root, List.of("src/main/java"), "https://example.invalid/fixture.git", "0".repeat(40))));
    }

    private static Set<String> edges(JsonNode document) {
        return java.util.stream.StreamSupport.stream(document.path("edges").spliterator(), false)
                .map(e -> e.path("from").asText() + " -> " + e.path("to").asText() + " [" + e.path("kind").asText() + "]")
                .collect(Collectors.toSet());
    }

    @Test void reachableExplicitBodyAndHelperSurviveFreshParserAllocations() throws Exception {
        Fixture fixture = fixture("public record R(boolean flag) { public boolean flag(){return helper(flag);} private boolean helper(boolean value){return value;} }");
        Files.writeString(fixture.root.resolve("src/main/java/demo/Controller.java"), """
                package demo;
                import org.springframework.web.bind.annotation.*;
                @RestController public class Controller {
                    @GetMapping("/record") public boolean route(){return new R(true).flag();}
                }
                """);
        for (int i = 0; i < 12; i++) {
            Set<String> actual = edges(graph(fixture.root));
            assertTrue(actual.contains("java:demo.Controller#route() -> java:demo.R#flag() [calls]"));
            assertTrue(actual.contains("java:demo.R#flag() -> java:demo.R#helper(boolean) [calls]"));
        }
    }

    @Test void interfaceImplementationDeduplicatesOnlyTheSameCanonicalAccessor() throws Exception {
        Fixture fixture = fixture("public record R(boolean flag) implements I { public boolean flag(){return helper(flag);} private boolean helper(boolean value){return value;} }");
        Files.writeString(fixture.root.resolve("src/main/java/demo/I.java"), "package demo; public interface I { boolean flag(); }\n");
        Files.writeString(fixture.root.resolve("src/main/java/demo/Controller.java"), """
                package demo;
                import org.springframework.web.bind.annotation.*;
                @RestController public class Controller {
                    @GetMapping("/record") public boolean route(){I value=new R(true); return value.flag();}
                }
                """);
        JsonNode document = graph(fixture.root);
        assertTrue(edges(document).contains("java:demo.I#flag() -> java:demo.R#flag() [implemented_by]"));
        assertTrue(edges(document).contains("java:demo.R#flag() -> java:demo.R#helper(boolean) [calls]"));
        for (JsonNode edge : document.path("edges")) if (edge.path("kind").asText().equals("implemented_by"))
            assertEquals("certain", edge.path("certainty").asText());
    }
}
