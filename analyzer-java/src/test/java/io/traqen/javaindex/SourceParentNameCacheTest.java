package io.traqen.javaindex;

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

class SourceParentNameCacheTest {
    private final CallChainAnalyzer analyzer = new CallChainAnalyzer();

    private static final class CountedParent extends ClassOrInterfaceType {
        int resolutions;
        boolean fail;
        final ResolvedReferenceType result;
        CountedParent() {
            setName("Parent");
            result = new ReferenceTypeImpl(new ReflectionTypeSolver(true).solveType("java.lang.String"));
        }
        @Override public ResolvedReferenceType resolve() {
            resolutions++;
            if (fail) throw new IllegalStateException("synthetic unresolved parent");
            return result;
        }
    }

    private Field field(String name) throws Exception {
        Field field = CallChainAnalyzer.class.getDeclaredField(name);
        field.setAccessible(true);
        return field;
    }
    @SuppressWarnings("unchecked")
    private Map<ClassOrInterfaceType, String> cache() throws Exception {
        return (Map<ClassOrInterfaceType, String>) field("sourceParentNames").get(analyzer);
    }
    private int characters() throws Exception { return field("sourceParentNameCharacters").getInt(analyzer); }
    private int maximum(String name) throws Exception { return field(name).getInt(null); }
    private String resolve(ClassOrInterfaceType parent) throws Exception {
        Method method = CallChainAnalyzer.class.getDeclaredMethod("resolvedSourceParentName", ClassOrInterfaceType.class);
        method.setAccessible(true);
        try { return (String) method.invoke(analyzer, parent); }
        catch (InvocationTargetException failure) {
            if (failure.getCause() instanceof RuntimeException runtime) throw runtime;
            if (failure.getCause() instanceof Error error) throw error;
            throw failure;
        }
    }

    @Test void successfulNamesAreReusedByIdentityOnly() throws Exception {
        CountedParent first = new CountedParent(), second = new CountedParent();
        assertEquals("java.lang.String", resolve(first));
        first.fail = true; // A cache hit must not re-enter the resolver.
        assertEquals("java.lang.String", resolve(first));
        assertEquals(1, first.resolutions);
        assertEquals("java.lang.String", resolve(second));
        assertEquals(1, second.resolutions);
        assertEquals(2, cache().size());
        assertEquals(2 * "java.lang.String".length(), characters());
    }

    @Test void failuresAreRetriedAndNeverBecomeCachedFallbacks() throws Exception {
        CountedParent parent = new CountedParent();
        parent.fail = true;
        assertThrows(IllegalStateException.class, () -> resolve(parent));
        assertThrows(IllegalStateException.class, () -> resolve(parent));
        assertTrue(cache().isEmpty());
        assertEquals(0, characters());
        parent.fail = false;
        assertEquals("java.lang.String", resolve(parent));
        assertEquals("java.lang.String", resolve(parent));
        assertEquals(3, parent.resolutions);
    }

    @Test void characterBudgetDoesNotReplaceTheRealResult() throws Exception {
        int used = maximum("MAX_SOURCE_PARENT_NAME_CACHE_CHARACTERS") - 1;
        field("sourceParentNameCharacters").setInt(analyzer, used);
        CountedParent parent = new CountedParent();
        assertEquals("java.lang.String", resolve(parent));
        assertEquals("java.lang.String", resolve(parent));
        assertEquals(2, parent.resolutions);
        assertTrue(cache().isEmpty());
        assertEquals(used, characters());
    }

    @Test void entryBudgetDoesNotReplaceTheRealResult() throws Exception {
        int max = maximum("MAX_SOURCE_PARENT_NAME_CACHE_ENTRIES");
        for (int i = 0; i < max; i++) cache().put(new ClassOrInterfaceType(), "x");
        field("sourceParentNameCharacters").setInt(analyzer, max);
        CountedParent parent = new CountedParent();
        assertEquals("java.lang.String", resolve(parent));
        assertEquals("java.lang.String", resolve(parent));
        assertEquals(2, parent.resolutions);
        assertEquals(max, cache().size());
        assertFalse(cache().containsKey(parent));
        assertEquals(max, characters());
    }

    @Test void testStageClearsProductionNamesBeforeReadingInputs() throws Exception {
        CountedParent parent = new CountedParent();
        resolve(parent);
        Method method = CallChainAnalyzer.class.getDeclaredMethod("withTests", TestSources.Inputs.class,
                CallChainAnalyzer.AnalysisResult.class);
        method.setAccessible(true);
        // Stop immediately after the entry reset, without starting any test-source analysis.
        InvocationTargetException failure = assertThrows(InvocationTargetException.class,
                () -> method.invoke(analyzer, new Object[] { null, null }));
        assertInstanceOf(NullPointerException.class, failure.getCause());
        assertTrue(cache().isEmpty());
        assertEquals(0, characters());
        assertEquals("java.lang.String", resolve(parent));
        assertEquals(2, parent.resolutions);
    }
}
