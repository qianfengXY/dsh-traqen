package io.traqen.javaindex;

import com.github.javaparser.StaticJavaParser;
import com.github.javaparser.ast.body.TypeDeclaration;
import com.github.javaparser.ast.type.ClassOrInterfaceType;
import com.github.javaparser.resolution.model.typesystem.ReferenceTypeImpl;
import com.github.javaparser.resolution.types.ResolvedReferenceType;
import com.github.javaparser.symbolsolver.resolution.typesolvers.ReflectionTypeSolver;
import java.lang.reflect.Field;
import java.lang.reflect.InvocationTargetException;
import java.lang.reflect.Method;
import java.util.Map;
import org.junit.jupiter.api.Test;
import static org.junit.jupiter.api.Assertions.*;

class SourceSubtypeMemoTest {
    private final CallChainAnalyzer analyzer = new CallChainAnalyzer();

    private static final class CountedParent extends ClassOrInterfaceType {
        int resolutions;
        Throwable failure;
        final ResolvedReferenceType result;
        CountedParent(String name) {
            setName(name);
            result = new ReferenceTypeImpl(new ReflectionTypeSolver(true).solveType("java.lang.String")) {
                @Override public String getQualifiedName() { return name; }
            };
        }
        @Override public ResolvedReferenceType resolve() {
            resolutions++;
            if (failure instanceof RuntimeException runtime) throw runtime;
            if (failure instanceof Error error) throw error;
            return result;
        }
    }

    private Field field(String name) throws Exception {
        Field field = CallChainAnalyzer.class.getDeclaredField(name);
        field.setAccessible(true);
        return field;
    }
    @SuppressWarnings("unchecked")
    private Map<Object, Boolean> memo() throws Exception {
        return (Map<Object, Boolean>) field("sourceSubtypeMemo").get(analyzer);
    }
    @SuppressWarnings("unchecked")
    private Map<String, Object> types() throws Exception {
        return (Map<String, Object>) field("types").get(analyzer);
    }
    private Object add(String name, CountedParent... parents) throws Exception {
        var unit = StaticJavaParser.parse("class " + name + " {}");
        var declaration = unit.getClassByName(name).orElseThrow();
        for (CountedParent parent : parents) declaration.getImplementedTypes().add(parent);
        Method index = CallChainAnalyzer.class.getDeclaredMethod("indexType", TypeDeclaration.class,
                String.class, String.class, boolean.class);
        index.setAccessible(true);
        index.invoke(analyzer, declaration, name, "Fixture.java", false);
        return types().get(name);
    }
    private boolean subtype(Object candidate, String target) throws Exception {
        Class<?> typeInfo = Class.forName("io.traqen.javaindex.CallChainAnalyzer$TypeInfo");
        Method method = CallChainAnalyzer.class.getDeclaredMethod("sourceSubtype", typeInfo, String.class);
        method.setAccessible(true);
        return (boolean) method.invoke(analyzer, candidate, target);
    }
    private long hits() throws Exception { return field("sourceSubtypeMemoHits").getLong(analyzer); }

    @Test void cyclicRecursiveFalseIsNotMemoizedAsATopLevelFalse() throws Exception {
        Object a = add("A", new CountedParent("B"), new CountedParent("Target"));
        Object b = add("B", new CountedParent("A"));
        assertTrue(subtype(a, "Target"));
        assertEquals(Map.of(a, true), memo()); // B was false only because A was already seen.
        assertTrue(subtype(b, "Target"));
        assertTrue(subtype(b, "Target"));
        assertEquals(1, hits());
    }

    @Test void successfulFalseAndTrueRootsAreCachedButTargetsAreNotMixed() throws Exception {
        Object a = add("A", new CountedParent("B"));
        Object b = add("B", new CountedParent("A"));
        assertFalse(subtype(a, "Missing"));
        assertFalse(subtype(a, "Missing"));
        assertEquals(1, hits());
        assertTrue(subtype(a, "B"));
        assertEquals(Map.of(a, true), memo());
        assertTrue(subtype(a, "B"));
        assertEquals(2, hits());
        assertFalse(subtype(b, "Missing"));
        assertEquals(Map.of(b, false), memo());
    }

    @Test void fallbackMatchesAreRetriedRatherThanMemoized() throws Exception {
        add("Target");
        CountedParent parent = new CountedParent("Target");
        parent.failure = new IllegalStateException("synthetic parent failure");
        Object root = add("Root", parent);
        assertTrue(subtype(root, "Target"));
        assertTrue(subtype(root, "Target"));
        assertEquals(2, parent.resolutions);
        assertTrue(memo().isEmpty());
        assertEquals(0, hits());
        parent.failure = null;
        assertTrue(subtype(root, "Target"));
        assertTrue(subtype(root, "Target"));
        assertEquals(3, parent.resolutions);
        assertEquals(1, hits());
    }

    @Test void failureInAnEarlierRecursiveBranchPreventsCachingALaterMatch() throws Exception {
        CountedParent broken = new CountedParent("Unknown");
        broken.failure = new StackOverflowError("synthetic recursive resolution failure");
        add("Branch", broken);
        Object root = add("Root", new CountedParent("Branch"), new CountedParent("Target"));
        assertTrue(subtype(root, "Target"));
        assertTrue(subtype(root, "Target"));
        assertEquals(2, broken.resolutions);
        assertTrue(memo().isEmpty());
    }

    @Test void shortCircuitDoesNotResolveLaterParentsJustToQualifyForCaching() throws Exception {
        CountedParent unvisited = new CountedParent("Unvisited");
        unvisited.failure = new AssertionError("must stay unvisited");
        Object root = add("Root", new CountedParent("Target"), unvisited);
        assertTrue(subtype(root, "Target"));
        assertTrue(subtype(root, "Target"));
        assertEquals(0, unvisited.resolutions);
        assertEquals(1, hits());
    }

    @Test void fullBudgetStillComputesTheRealResultWithoutEvictingOrCaching() throws Exception {
        Object root = add("Root", new CountedParent("Target"));
        int maximum = field("MAX_SOURCE_SUBTYPE_MEMO_ENTRIES").getInt(null);
        field("sourceSubtypeMemoTarget").set(analyzer, "Target");
        for (int i = 0; i < maximum; i++) memo().put(new Object(), false);
        assertTrue(subtype(root, "Target"));
        assertTrue(subtype(root, "Target"));
        assertEquals(maximum, memo().size());
        assertFalse(memo().containsKey(root));
        assertEquals(0, hits());
    }

    @Test void indexEntryInvalidatesEvenWhenTypeCountDoesNotChange() throws Exception {
        Object root = add("Root");
        assertFalse(subtype(root, "Target"));
        int size = types().size();
        add("Root"); // Duplicate-only update must invalidate, not merely types.size changes.
        assertEquals(size, types().size());
        assertTrue(memo().isEmpty());
        assertNull(field("sourceSubtypeMemoTarget").get(analyzer));
    }

    @Test void testStageInvalidatesBeforeReadingInputs() throws Exception {
        Object root = add("Root");
        assertFalse(subtype(root, "Target"));
        Method method = CallChainAnalyzer.class.getDeclaredMethod("withTests", TestSources.Inputs.class,
                CallChainAnalyzer.AnalysisResult.class);
        method.setAccessible(true);
        // Stop after entry invalidation, without running source analysis.
        InvocationTargetException failure = assertThrows(InvocationTargetException.class,
                () -> method.invoke(analyzer, new Object[] { null, null }));
        assertInstanceOf(NullPointerException.class, failure.getCause());
        assertTrue(memo().isEmpty());
        assertNull(field("sourceSubtypeMemoTarget").get(analyzer));
    }
}
