package io.traqen.javaindex;

import com.fasterxml.jackson.databind.ObjectMapper;
import com.github.javaparser.StaticJavaParser;
import com.github.javaparser.ast.body.TypeDeclaration;
import com.github.javaparser.symbolsolver.resolution.typesolvers.CombinedTypeSolver;
import java.lang.reflect.Constructor;
import java.lang.reflect.Field;
import java.lang.reflect.Method;
import java.nio.file.Path;
import java.util.*;
import org.junit.jupiter.api.Test;
import static io.traqen.javaindex.IndexDocument.object;
import static org.junit.jupiter.api.Assertions.*;

class ResolutionScratchReleaseTest {
    private static final ObjectMapper JSON = new ObjectMapper();
    private static final List<String> MAPS = List.of("expressionTypes", "noiseTypes", "anonymousTypes", "anonymousNames",
            "anonymousLocations", "locations", "oldIds", "sourceFiles", "lombokSettings", "accessorOptionsCache",
            "mapperCache", "implementationAncestorNames", "sourceParentNames", "sourceSubtypeMemo", "mapperEntityNames");
    private static final List<String> COLLECTIONS = List.of("expressionsInProgress", "noisePending", "modeledLogCalls",
            "unsupportedAccessors", "queue", "anonymousPending", "visited", "checkedSignatures", "invalidSymbolIds", "mapperDiagnosed");
    private static Field field(String name) throws Exception {
        Field field = CallChainAnalyzer.class.getDeclaredField(name); field.setAccessible(true); return field;
    }
    @SuppressWarnings("unchecked")
    private static Map<Object, Object> map(CallChainAnalyzer analyzer, String name) throws Exception {
        return (Map<Object, Object>) field(name).get(analyzer);
    }
    @SuppressWarnings("unchecked")
    private static Collection<Object> collection(CallChainAnalyzer analyzer, String name) throws Exception {
        return (Collection<Object>) field(name).get(analyzer);
    }
    private static void release(CallChainAnalyzer analyzer) throws Exception {
        Method method = CallChainAnalyzer.class.getDeclaredMethod("releaseResolutionScratch");
        method.setAccessible(true); method.invoke(analyzer);
    }
    @SuppressWarnings("unchecked")
    private static Map<String, Object> serializedEdge(Object edge) throws Exception {
        Method method = edge.getClass().getDeclaredMethod("json"); method.setAccessible(true);
        return (Map<String, Object>) method.invoke(edge);
    }

    @Test void ownedOuterContainersCanBeClearedWithoutTouchingSerializedPayloadsOrProofs() throws Exception {
        CallChainAnalyzer analyzer = new CallChainAnalyzer();
        for (String name : MAPS) map(analyzer, name).put(new Object(), new Object());
        for (String name : COLLECTIONS) collection(analyzer, name).add(new Object());
        for (String name : List.of("implementationAncestorNameCharacters", "sourceParentNameCharacters", "mapperEntityNameCharacters"))
            field(name).setInt(analyzer, 7);
        field("sourceSubtypeMemoTarget").set(analyzer, "retained-until-release");
        Path root = Path.of("target/tmp/retained-root"); field("root").set(analyzer, root);
        CombinedTypeSolver solver = new CombinedTypeSolver(); field("solver").set(analyzer, solver);
        TypeDeclaration<?> ast = StaticJavaParser.parse("class Kept { void method() {} }").getType(0);
        Class<?> typeInfo = Class.forName("io.traqen.javaindex.CallChainAnalyzer$TypeInfo");
        Constructor<?> constructor = typeInfo.getDeclaredConstructor(CallChainAnalyzer.class, String.class, String.class,
                TypeDeclaration.class, boolean.class);
        constructor.setAccessible(true);
        Object type = constructor.newInstance(analyzer, "Kept", "Kept.java", ast, false);
        map(analyzer, "types").put("Kept", type);

        Map<String, Object> at = object("file", "Kept.java", "startLine", 1, "endLine", 1);
        Map<String, Object> node = object("id", "java:Kept#method()", "kind", "symbol", "evidence", at);
        Map<String, Object> diagnostic = object("code", "CALL_UNRESOLVED", "message", "fixture", "evidence", at);
        map(analyzer, "nodes").put(node.get("id"), node);
        collection(analyzer, "diagnostics").add(diagnostic);
        Method dataEdge = CallChainAnalyzer.class.getDeclaredMethod("dataEdge", Map.class, String.class, String.class,
                String.class, String.class, Map.class, String.class, List.class);
        dataEdge.setAccessible(true);
        dataEdge.invoke(null, map(analyzer, "edges"), "java:Kept#method()", "table:kept", "accesses", "certain", at, "read", List.of());
        Object edge = map(analyzer, "edges").values().iterator().next();
        Map<String, Object> edgeJson = serializedEdge(edge);
        // Mirrors run's independent outer lists; payload maps intentionally remain shared.
        Map<String, Object> production = object("nodes", new ArrayList<>(map(analyzer, "nodes").values()),
                "edges", List.of(edgeJson), "diagnostics", new ArrayList<>(collection(analyzer, "diagnostics")));
        // Mirrors withTests' frozen map copies and fresh outer lists.
        Map<String, Object> tested = object("nodes", new ArrayList<>(List.of(new LinkedHashMap<>(node))),
                "edges", new ArrayList<>(List.of(new LinkedHashMap<>(edgeJson))),
                "diagnostics", new ArrayList<>(new LinkedHashSet<>(collection(analyzer, "diagnostics"))));
        Map<String, Object> proof = object("sourceMethod", node.get("id"), "evidence", at, "newCategory", "unknown");
        Collection<Object> proofs = collection(analyzer, "classificationProofs"); proofs.add(proof);
        byte[] productionBefore = JSON.writeValueAsBytes(production), testedBefore = JSON.writeValueAsBytes(tested);
        byte[] proofsBefore = JSON.writeValueAsBytes(proofs);
        release(analyzer);
        release(analyzer); // Idempotent and never clears payload values recursively.
        for (String name : MAPS) assertTrue(map(analyzer, name).isEmpty(), name);
        for (String name : COLLECTIONS) assertTrue(collection(analyzer, name).isEmpty(), name);
        for (String name : List.of("nodes", "edges")) assertTrue(map(analyzer, name).isEmpty(), name);
        assertTrue(collection(analyzer, "diagnostics").isEmpty());
        for (String name : List.of("implementationAncestorNameCharacters", "sourceParentNameCharacters", "mapperEntityNameCharacters"))
            assertEquals(0, field(name).getInt(analyzer));
        assertNull(field("sourceSubtypeMemoTarget").get(analyzer));
        assertSame(type, map(analyzer, "types").get("Kept"));
        assertSame(root, field("root").get(analyzer)); assertSame(solver, field("solver").get(analyzer));
        assertSame(proofs, field("classificationProofs").get(analyzer)); assertSame(proof, proofs.iterator().next());
        assertArrayEquals(productionBefore, JSON.writeValueAsBytes(production));
        assertArrayEquals(testedBefore, JSON.writeValueAsBytes(tested));
        assertArrayEquals(proofsBefore, JSON.writeValueAsBytes(proofs));
        assertEquals(edgeJson, serializedEdge(edge)); // The detached Edge's evidence content was not cleared.
    }

    @Test void actualAnalysisStillRunsJpaHttpTestAndControllerPostpassesAfterRelease() throws Exception {
        Path root = JpaDataOperationsTest.fixture(Map.of("demo.Boundary", """
                package demo;
                @org.springframework.web.bind.annotation.RestController
                class Boundary implements vendor.MissingApi {}
                """), "owners.save(new Owner());");
        JpaDataOperationsTest.put(root, "src/test/java/demo/Tests.java", """
                package demo;
                import org.junit.jupiter.api.Test;
                import org.springframework.test.web.servlet.MockMvc;
                import static org.springframework.test.web.servlet.request.MockMvcRequestBuilders.post;
                class Tests {
                    MockMvc mvc;
                    @Test void request() { mvc.perform(post("/owners/new")); }
                }
                """);
        var roots = List.of("src/main/java");
        var result = CallChainAnalyzer.analyze(root, roots, List.of(),
                JavaHttpAnalyzer.analyze(root, roots, "https://example.invalid/scratch.git", "0".repeat(40)),
                FrameworkRules.none(), List.of("src/test/java"), List.of(), true, true, false);
        var document = JSON.valueToTree(result.document());
        assertTrue(java.util.stream.StreamSupport.stream(document.path("nodes").spliterator(), false)
                .anyMatch(node -> node.path("id").asText().equals("table:owners") && node.has("jpaEntities")));
        assertTrue(java.util.stream.StreamSupport.stream(document.path("edges").spliterator(), false)
                .anyMatch(edge -> edge.path("from").asText().equals("test:demo.Tests#request") && edge.has("requestSources")));
        assertTrue(java.util.stream.StreamSupport.stream(document.path("diagnostics").spliterator(), false)
                .anyMatch(diagnostic -> diagnostic.path("code").asText().equals("CONTROLLER_PARENT_UNRESOLVED")));
        JpaDataOperationsTest.valid(document);
    }
}
