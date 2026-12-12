package io.traqen.javaindex;

import java.lang.reflect.InvocationTargetException;
import java.lang.reflect.Method;
import java.util.*;
import org.junit.jupiter.api.Test;
import static io.traqen.javaindex.IndexDocument.object;
import static org.junit.jupiter.api.Assertions.*;

/** Pure serialized-data indexes, checked against the original scan predicates. */
class DataOperationLookupTest {
    private static Object invoke(String name, Class<?>[] parameters, Object... arguments) throws Exception {
        Method method = CallChainAnalyzer.class.getDeclaredMethod(name, parameters);
        method.setAccessible(true);
        try { return method.invoke(null, arguments); }
        catch (InvocationTargetException failure) {
            if (failure.getCause() instanceof RuntimeException runtime) throw runtime;
            if (failure.getCause() instanceof Error error) throw error;
            throw failure;
        }
    }
    @SuppressWarnings("unchecked")
    private static Set<Object> evidenceIndex(List<Map<String, Object>> diagnostics) throws Exception {
        return (Set<Object>) invoke("overloadIndependentEvidence", new Class<?>[] { List.class }, diagnostics);
    }
    private static boolean oldUnresolved(List<Map<String, Object>> diagnostics, Object at) {
        return diagnostics.stream().anyMatch(d -> "CALL_UNRESOLVED".equals(d.get("code"))
                && at.equals(d.get("evidence")) && String.valueOf(d.get("message")).contains("overload_independent"));
    }
    private static void oldRemove(List<Map<String, Object>> diagnostics, List<Object> sites) {
        for (Object sqlAt : sites)
            diagnostics.removeIf(d -> "SQL_NOT_ANALYZED".equals(d.get("code")) && sqlAt.equals(d.get("evidence")));
    }
    private static void indexedRemove(List<Map<String, Object>> diagnostics, List<Object> orderedSites) throws Exception {
        Set<Object> sites = new HashSet<>();
        for (Object sqlAt : orderedSites)
            invoke("collectAnalyzedSqlEvidence", new Class<?>[] { List.class, Set.class, Object.class }, diagnostics, sites, sqlAt);
        invoke("removeAnalyzedSqlDiagnostics", new Class<?>[] { List.class, Set.class }, diagnostics, sites);
    }
    private static Map<String, Object> at(int line) {
        return object("file", "Fixture.java", "startLine", line, "endLine", line);
    }
    private static Map<String, Object> diagnostic(Object code, Object evidence, Object message) {
        return object("code", code, "evidence", evidence, "message", message);
    }
    private static String edgeKey(Map<String, Object> edge) {
        return edge.get("from") + "\u0000" + edge.get("to") + "\u0000" + edge.get("kind")
                + (edge.containsKey("mocked") ? "\u0000" + edge.get("mocked") : "");
    }
    @SuppressWarnings("unchecked")
    private static Map<Object, List<String>> accessIndex(Map<String, Map<String, Object>> original) throws Exception {
        return (Map<Object, List<String>>) invoke("originalAccessesByFrom", new Class<?>[] { Map.class }, original);
    }

    @Test void unresolvedIndexUsesFullEvidenceAndExactCodeAndMessagePredicate() throws Exception {
        var first = at(1);
        var richer = new LinkedHashMap<String, Object>(first); richer.put("extra", "distinct");
        List<Map<String, Object>> diagnostics = List.of(
                diagnostic("CALL_UNRESOLVED", first, "prefix overload_independent suffix"),
                diagnostic("CALL_UNRESOLVED", new LinkedHashMap<>(first), "overload_independent"),
                diagnostic("SQL_NOT_ANALYZED", at(2), "overload_independent"),
                diagnostic("CALL_UNRESOLVED", at(3), null),
                diagnostic("CALL_UNRESOLVED", at(4), 42),
                diagnostic(null, at(5), "overload_independent"),
                diagnostic("CALL_UNRESOLVED", null, "overload_independent"),
                object("code", "CALL_UNRESOLVED"), object());
        Set<Object> index = evidenceIndex(diagnostics);
        for (Object query : List.of(first, richer, at(2), at(3), at(4), at(5), at(6)))
            assertEquals(oldUnresolved(diagnostics, query), index.contains(query));
        assertTrue(index.contains(new LinkedHashMap<>(first)));
        assertFalse(index.contains(richer));
        assertTrue(evidenceIndex(List.of()).isEmpty());
    }

    @Test void deferredSqlRemovalPreservesUnmatchedOrderDuplicatesAndObjects() throws Exception {
        var a = at(1); var b = at(2);
        var richer = new LinkedHashMap<String, Object>(a); richer.put("extra", true);
        var keep = diagnostic("CALL_UNRESOLVED", a, "overload_independent");
        List<Map<String, Object>> input = List.of(
                diagnostic("SQL_NOT_ANALYZED", a, "first"), keep,
                diagnostic("SQL_NOT_ANALYZED", new LinkedHashMap<>(a), "duplicate"),
                diagnostic("SQL_NOT_ANALYZED", richer, "different complete map"),
                diagnostic("SQL_NOT_ANALYZED", null, null), object("code", "SQL_NOT_ANALYZED"),
                diagnostic(null, b, null), keep, diagnostic("SQL_NOT_ANALYZED", b, "last"), object());
        List<Object> sites = List.of(a, b, new LinkedHashMap<>(a));
        var expected = new ArrayList<>(input); var actual = new ArrayList<>(input);
        oldRemove(expected, sites); indexedRemove(actual, sites);
        assertEquals(expected, actual);
        for (int i = 0; i < expected.size(); i++) assertSame(expected.get(i), actual.get(i));
        assertSame(keep, actual.get(0));
        assertEquals(10, input.size());
        var unchanged = new ArrayList<>(input); indexedRemove(unchanged, List.of());
        assertEquals(input, unchanged);
        indexedRemove(new ArrayList<>(), List.of(a));
    }

    @Test void nullSqlSiteKeepsTheOriginalShortCircuitAndFailureBehavior() throws Exception {
        var a = at(1);
        var other = diagnostic("CALL_UNRESOLVED", null, null);
        var only = diagnostic("SQL_NOT_ANALYZED", a, "remove before null");
        List<Object> sites = Arrays.asList(a, null);
        var expected = new ArrayList<>(List.of(only, other));
        var actual = new ArrayList<>(expected);
        oldRemove(expected, sites); indexedRemove(actual, sites);
        assertEquals(expected, actual); // No SQL diagnostics remain, so sqlAt.equals is not evaluated.
        var remaining = diagnostic("SQL_NOT_ANALYZED", at(2), "must still throw");
        expected = new ArrayList<>(List.of(only, remaining, other));
        actual = new ArrayList<>(expected);
        final var oldFailure = expected; final var newFailure = actual;
        assertThrows(NullPointerException.class, () -> oldRemove(oldFailure, sites));
        assertThrows(NullPointerException.class, () -> indexedRemove(newFailure, sites));
        assertEquals(oldFailure, newFailure);
    }

    @Test void originalAccessIndexPreservesFullMockedKeysAndLastWriteWins() throws Exception {
        Map<String, Map<String, Object>> original = new TreeMap<>();
        var first = object("from", "m", "to", "t", "kind", "accesses", "payload", "first");
        var last = object("from", "m", "to", "t", "kind", "accesses", "payload", "last");
        var yes = object("from", "m", "to", "t", "kind", "accesses", "mocked", true);
        var no = object("from", "m", "to", "t", "kind", "accesses", "mocked", false);
        var nullMock = object("from", "m", "to", "t", "kind", "accesses", "mocked", null);
        var call = object("from", "m", "to", "t", "kind", "calls");
        for (var edge : List.of(first, yes, call, no, nullMock, last)) original.put(edgeKey(edge), edge);
        Map<Object, List<String>> index = accessIndex(original);
        for (String caller : List.of("m", "absent")) {
            List<String> oldKeys = new ArrayList<>();
            for (var old : original.entrySet()) if (old.getValue().get("from").equals(caller)
                    && old.getValue().get("kind").equals("accesses")) oldKeys.add(old.getKey());
            assertEquals(oldKeys, index.getOrDefault(caller, List.of()));
            boolean any = original.values().stream().anyMatch(e -> caller.equals(e.get("from")) && "accesses".equals(e.get("kind")));
            assertEquals(any, index.containsKey(caller));
        }
        assertEquals(4, index.get("m").size());
        assertSame(last, original.get(edgeKey(first)));
        assertTrue(accessIndex(Map.of()).isEmpty());
    }

    @Test void accessPresenceHandlesNullOrMissingFieldsWhereOriginalAnyMatchDoes() throws Exception {
        Map<String, Map<String, Object>> original = new TreeMap<>();
        original.put("missing", object());
        original.put("nullFrom", object("from", null, "kind", "accesses"));
        original.put("nullKind", object("from", "m", "kind", null));
        var index = accessIndex(original);
        for (String caller : List.of("m", "other"))
            assertEquals(original.values().stream().anyMatch(e -> caller.equals(e.get("from")) && "accesses".equals(e.get("kind"))),
                    index.containsKey(caller));
    }

    @Test void randomDiagnosticCollectionsMatchOriginalScanAndRemoval() throws Exception {
        Random random = new Random(0xDA7A);
        Object[] codes = { "CALL_UNRESOLVED", "SQL_NOT_ANALYZED", "OTHER", null };
        Object[] messages = { "overload_independent", "not modeled", null, 7 };
        for (int trial = 0; trial < 200; trial++) {
            List<Map<String, Object>> diagnostics = new ArrayList<>();
            for (int i = 0; i < 40; i++) diagnostics.add(diagnostic(codes[random.nextInt(codes.length)],
                    random.nextInt(5) == 0 ? null : at(random.nextInt(6)), messages[random.nextInt(messages.length)]));
            Set<Object> index = evidenceIndex(diagnostics);
            for (int line = 0; line < 8; line++) assertEquals(oldUnresolved(diagnostics, at(line)), index.contains(at(line)));
            List<Object> sites = new ArrayList<>();
            for (int i = 0; i < 8; i++) sites.add(at(random.nextInt(8)));
            var expected = new ArrayList<>(diagnostics); var actual = new ArrayList<>(diagnostics);
            oldRemove(expected, sites); indexedRemove(actual, sites);
            assertEquals(expected, actual, "trial " + trial);
            for (int i = 0; i < expected.size(); i++) assertSame(expected.get(i), actual.get(i));
        }
    }
}
