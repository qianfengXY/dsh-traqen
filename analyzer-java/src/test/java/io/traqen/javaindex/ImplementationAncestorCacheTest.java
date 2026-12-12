package io.traqen.javaindex;

import com.github.javaparser.resolution.model.typesystem.ReferenceTypeImpl;
import com.github.javaparser.resolution.types.ResolvedReferenceType;
import com.github.javaparser.symbolsolver.resolution.typesolvers.ReflectionTypeSolver;
import org.junit.jupiter.api.Test;
import java.lang.reflect.Field;
import java.lang.reflect.Method;
import java.util.*;
import static org.junit.jupiter.api.Assertions.*;

class ImplementationAncestorCacheTest {
    private final CallChainAnalyzer analyzer = new CallChainAnalyzer();
    private Field field(String name) throws Exception {
        Field f = CallChainAnalyzer.class.getDeclaredField(name); f.setAccessible(true); return f;
    }
    @SuppressWarnings("unchecked")
    private Map<Object, Set<String>> cache() throws Exception {
        return (Map<Object, Set<String>>) field("implementationAncestorNames").get(analyzer);
    }
    private int characters() throws Exception {
        return field("implementationAncestorNameCharacters").getInt(analyzer);
    }
    private int maximum(String name) throws Exception { return field(name).getInt(null); }
    private void remember(List<ResolvedReferenceType> ancestors) throws Exception {
        Class<?> type = Class.forName("io.traqen.javaindex.CallChainAnalyzer$TypeInfo");
        Method m = CallChainAnalyzer.class.getDeclaredMethod("rememberImplementationAncestorNames", type, List.class);
        m.setAccessible(true); m.invoke(analyzer, null, ancestors);
    }
    private ResolvedReferenceType stringType() {
        return new ReferenceTypeImpl(new ReflectionTypeSolver(true).solveType("java.lang.String"));
    }
    @Test void completeNamesAreImmutableAndDeduplicated() throws Exception {
        var type = stringType(); remember(List.of(type, type));
        assertEquals(Set.of("java.lang.String"), cache().get(null));
        assertEquals("java.lang.String".length(), characters());
        assertThrows(UnsupportedOperationException.class, () -> cache().get(null).add("bad"));
        remember(List.of()); // A complete prior entry is never replaced.
        assertEquals(Set.of("java.lang.String"), cache().get(null));
    }
    @Test void emptyCompleteAncestryCanBeCached() throws Exception {
        remember(List.of()); assertEquals(Set.of(), cache().get(null)); assertEquals(0, characters());
    }
    @Test void collectionFailurePublishesNothing() throws Exception {
        remember(Arrays.asList(stringType(), null));
        assertTrue(cache().isEmpty()); assertEquals(0, characters());
        remember(new AbstractList<ResolvedReferenceType>() {
            public int size() { throw new IllegalStateException("synthetic"); }
            public ResolvedReferenceType get(int index) { throw new AssertionError(); }
        });
        assertTrue(cache().isEmpty());
    }
    @Test void perTypeEntryLimitFallsBackWithoutCaching() throws Exception {
        remember(Collections.nCopies(maximum("MAX_ANCESTOR_NAMES_PER_TYPE") + 1, null));
        assertTrue(cache().isEmpty()); assertEquals(0, characters());
    }
    @Test void characterBudgetRejectsWholeEntryWithoutPartialState() throws Exception {
        int used = maximum("MAX_ANCESTOR_NAME_CACHE_CHARACTERS") - 1;
        field("implementationAncestorNameCharacters").setInt(analyzer, used);
        remember(List.of(stringType())); assertTrue(cache().isEmpty()); assertEquals(used, characters());
    }
    @Test void typeBudgetPreventsFurtherEntries() throws Exception {
        int max = maximum("MAX_ANCESTOR_NAME_CACHE_TYPES");
        for (int i = 0; i < max; i++) cache().put(new Object(), Set.of());
        remember(List.of(stringType()));
        assertEquals(max, cache().size()); assertFalse(cache().containsKey(null)); assertEquals(0, characters());
    }
}
