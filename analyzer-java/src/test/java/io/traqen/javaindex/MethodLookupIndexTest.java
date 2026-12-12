package io.traqen.javaindex;

import com.github.javaparser.Position;
import com.github.javaparser.Range;
import com.github.javaparser.ast.body.ClassOrInterfaceDeclaration;
import com.github.javaparser.ast.body.MethodDeclaration;
import com.github.javaparser.ast.body.TypeDeclaration;
import java.lang.reflect.Constructor;
import java.lang.reflect.Field;
import java.lang.reflect.InvocationTargetException;
import java.lang.reflect.Method;
import java.util.*;
import org.junit.jupiter.api.Test;
import static io.traqen.javaindex.IndexDocument.object;
import static org.junit.jupiter.api.Assertions.*;

/** Lookup-only fixtures: no parser, solver, id() or analyzer execution. */
class MethodLookupIndexTest {
    private final CallChainAnalyzer analyzer = new CallChainAnalyzer();
    private final SortedMap<String, Object> types = new TreeMap<>();

    private static Field field(Class<?> type, String name) throws Exception {
        Field field = type.getDeclaredField(name); field.setAccessible(true); return field;
    }
    private static Object value(Object owner, String name) throws Exception { return field(owner.getClass(), name).get(owner); }
    private static Object invoke(String name, Class<?>[] parameters, Object... arguments) throws Exception {
        Method method = CallChainAnalyzer.class.getDeclaredMethod(name, parameters); method.setAccessible(true);
        try { return method.invoke(null, arguments); }
        catch (InvocationTargetException failure) {
            if (failure.getCause() instanceof RuntimeException runtime) throw runtime;
            if (failure.getCause() instanceof Error error) throw error;
            throw failure;
        }
    }
    private Object type(String name, String file, boolean duplicate, boolean test) throws Exception {
        Class<?> type = Class.forName("io.traqen.javaindex.CallChainAnalyzer$TypeInfo");
        Constructor<?> constructor = type.getDeclaredConstructor(CallChainAnalyzer.class, String.class, String.class,
                TypeDeclaration.class, boolean.class);
        constructor.setAccessible(true);
        Object result = constructor.newInstance(analyzer, name, file, new ClassOrInterfaceDeclaration().setName(name), test);
        field(type, "duplicate").setBoolean(result, duplicate);
        types.put(name, result);
        return result;
    }
    @SuppressWarnings("unchecked")
    private Object method(Object owner, String name, String id, int begin, int end) throws Exception {
        Class<?> info = Class.forName("io.traqen.javaindex.CallChainAnalyzer$MethodInfo");
        Constructor<?> constructor = info.getDeclaredConstructor(CallChainAnalyzer.class, owner.getClass(), MethodDeclaration.class);
        constructor.setAccessible(true);
        MethodDeclaration ast = new MethodDeclaration().setName(name);
        if (begin > 0) ast.setRange(new Range(new Position(begin, 1), new Position(end, 30)));
        Object result = constructor.newInstance(analyzer, owner, ast);
        field(info, "id").set(result, id);
        ((List<Object>) value(owner, "methods")).add(result);
        return result;
    }
    @SuppressWarnings("unchecked")
    private List<Object> originalMethods(boolean excludeDuplicates) throws Exception {
        List<Object> result = new ArrayList<>();
        for (Object type : types.values()) if (!excludeDuplicates || !(boolean) value(type, "duplicate"))
            result.addAll((List<Object>) value(type, "methods"));
        return result;
    }
    @SuppressWarnings("unchecked")
    private static Map<String, List<Object>> buckets(List<Object> methods) throws Exception {
        return (Map<String, List<Object>>) invoke("methodsByFile", new Class<?>[] { List.class }, methods);
    }
    @SuppressWarnings("unchecked")
    private static List<Object> indexed(Map<String, List<Object>> byFile, Map<String, Object> at) throws Exception {
        return (List<Object>) invoke("containingMethods", new Class<?>[] { Map.class, Map.class }, byFile, at);
    }
    @SuppressWarnings("unchecked")
    private Map<String, Object> firstById() throws Exception {
        return (Map<String, Object>) invoke("firstMethodsById", new Class<?>[] { Collection.class }, types.values());
    }
    private static int span(Object method) {
        try {
            MethodDeclaration ast = (MethodDeclaration) value(method, "ast");
            return ast.getEnd().orElseThrow().line - ast.getBegin().orElseThrow().line;
        } catch (ReflectiveOperationException failure) { throw new AssertionError(failure); }
        catch (Exception failure) { throw new AssertionError(failure); }
    }
    private static List<Object> golden(List<Object> methods, Map<String, Object> at) throws Exception {
        List<Object> containing = new ArrayList<>();
        for (Object method : methods) {
            MethodDeclaration ast = (MethodDeclaration) value(method, "ast");
            Map<String, Object> outer = object("file", value(method, "file"),
                    "startLine", ast.getBegin().orElseThrow().line, "endLine", ast.getEnd().orElseThrow().line);
            if (outer.get("file").equals(at.get("file"))
                    && ((Number) outer.get("startLine")).intValue() <= ((Number) at.get("startLine")).intValue()
                    && ((Number) outer.get("endLine")).intValue() >= ((Number) at.get("endLine")).intValue()) containing.add(method);
        }
        containing.sort(Comparator.comparingInt(MethodLookupIndexTest::span)); // Stable, exactly as the old stream sort.
        return containing;
    }
    private static Map<String, Object> at(String file, int begin, int end) {
        return object("file", file, "startLine", begin, "endLine", end);
    }
    private static Object requireFirst(List<Object> containing, Map<String, Object> at) {
        if (containing.isEmpty()) throw new IllegalStateException("CALL_UNRESOLVED has no source method: " + at);
        return containing.get(0);
    }

    @Test void buildingIndexesDoesNotReadRangesOrComputeNullIds() throws Exception {
        Object owner = type("A", "A.java", false, false);
        Object missingRange = method(owner, "unresolved", null, 0, 0);
        var byFile = buckets(originalMethods(true));
        assertSame(missingRange, byFile.get("A.java").get(0));
        assertTrue(firstById().isEmpty());
        assertNull(value(missingRange, "id"));
        assertTrue(((MethodDeclaration) value(missingRange, "ast")).getRange().isEmpty());
    }

    @Test void nestedEqualSpanCrossFileAndMultilineCandidatesKeepOldOrder() throws Exception {
        Object owner = type("A", "Shared.java", false, false);
        Object outer = method(owner, "outer", "outer", 1, 30);
        Object firstTie = method(owner, "firstTie", "tie1", 4, 10);
        Object secondTie = method(owner, "secondTie", "tie2", 3, 9);
        method(owner, "crossStart", "cross", 6, 12);
        Object test = type("BTest", "Shared.java", false, true);
        Object nestedTest = method(test, "nestedTest", "test", 5, 6);
        Object duplicate = type("CDuplicate", "Shared.java", true, false);
        Object excluded = method(duplicate, "duplicate", "duplicate", 5, 6);
        Object foreign = type("D", "Other.java", false, false);
        method(foreign, "foreign", "foreign", 5, 6);
        List<Object> methods = originalMethods(true);
        assertFalse(methods.contains(excluded));
        var byFile = buckets(methods);
        var query = at("Shared.java", 5, 6);
        assertEquals(List.of(nestedTest, firstTie, secondTie, outer), indexed(byFile, query));
        for (var point : List.of(query, at("Shared.java", 4, 10), at("Shared.java", 6, 11),
                at("Shared.java", 1, 30), at("Other.java", 5, 6)))
            assertEquals(golden(methods, point), indexed(byFile, point));
    }

    @Test void noMatchRetainsTheSameExceptionAndMessage() throws Exception {
        Object owner = type("A", "A.java", false, false);
        method(owner, "m", "id", 2, 3);
        List<Object> methods = originalMethods(true);
        var byFile = buckets(methods);
        for (var point : List.of(at("Missing.java", 2, 3), at("A.java", 1, 4))) {
            IllegalStateException oldFailure = assertThrows(IllegalStateException.class,
                    () -> requireFirst(golden(methods, point), point));
            IllegalStateException newFailure = assertThrows(IllegalStateException.class,
                    () -> requireFirst(indexed(byFile, point), point));
            assertEquals(oldFailure.getMessage(), newFailure.getMessage());
        }
    }

    @Test void noiseIndexIsFirstWinsAcrossAllTypesIncludingDuplicateAndTestTypes() throws Exception {
        Object later = type("Z", "Z.java", false, false);
        method(later, "later", "same", 1, 2);
        Object earlierDuplicate = type("A", "A.java", true, false);
        Object first = method(earlierDuplicate, "first", "same", 1, 2);
        method(earlierDuplicate, "sameOwnerLater", "same", 3, 4);
        Object tests = type("B", "B.java", false, true);
        Object testMethod = method(tests, "test", "test-id", 1, 2);
        Object unresolved = method(tests, "unresolved", null, 0, 0);
        Object literalNull = method(tests, "literalNull", "null", 0, 0);
        var index = firstById();
        assertSame(first, index.get("same"));
        assertSame(testMethod, index.get("test-id"));
        assertSame(literalNull, index.get(String.valueOf((Object) null)));
        assertFalse(index.containsKey(null));
        assertNull(value(unresolved, "id"));
        for (String id : List.of("same", "test-id", "null", "missing")) {
            Object old = null;
            for (Object candidate : originalMethods(false)) if (id.equals(value(candidate, "id"))) { old = candidate; break; }
            assertSame(old, index.get(id));
        }
    }

    @Test void randomizedFileBucketsMatchStableContainingMethodScan() throws Exception {
        Random random = new Random(0xF11E);
        Object owner = type("A", "A.java", false, false);
        Object other = type("B", "B.java", false, false);
        for (int i = 0; i < 100; i++) {
            int begin = 1 + random.nextInt(30), end = begin + random.nextInt(10);
            method(random.nextBoolean() ? owner : other, "m" + i, "id" + i, begin, end);
        }
        List<Object> methods = originalMethods(true);
        var byFile = buckets(methods);
        for (int i = 0; i < 200; i++) {
            int begin = 1 + random.nextInt(40);
            var point = at(random.nextBoolean() ? "A.java" : "B.java", begin, begin + random.nextInt(5));
            assertEquals(golden(methods, point), indexed(byFile, point));
        }
    }
}
