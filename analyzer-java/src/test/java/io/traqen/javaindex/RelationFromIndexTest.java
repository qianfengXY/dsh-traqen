package io.traqen.javaindex;

import java.lang.reflect.Method;
import java.util.*;
import org.junit.jupiter.api.Test;
import static io.traqen.javaindex.IndexDocument.object;
import static org.junit.jupiter.api.Assertions.*;

/** Dynamic serialization golden: each side owns independent maps, lists and alias topology. */
class RelationFromIndexTest {
    @SuppressWarnings("unchecked")
    private static Map<Object, List<Map<String, Object>>> index(List<Map<String, Object>> relations) throws Exception {
        Method method = CallChainAnalyzer.class.getDeclaredMethod("relationsByFrom", List.class);
        method.setAccessible(true);
        return (Map<Object, List<Map<String, Object>>>) method.invoke(null, relations);
    }
    private static void append(List<Map<String, Object>> relations, Map<Object, List<Map<String, Object>>> byFrom,
                               String from, String to, String kind, Map<String, Object> at) throws Exception {
        Method method = CallChainAnalyzer.class.getDeclaredMethod("appendRelation", List.class, Map.class,
                String.class, String.class, String.class, Map.class, String.class, List.class);
        method.setAccessible(true);
        method.invoke(null, relations, byFrom, from, to, kind, at, "read", List.of("candidate"));
    }
    @SuppressWarnings("unchecked")
    private static Map<String, Object> addition(String from, String to, String kind, Map<String, Object> at) throws Exception {
        Method data = CallChainAnalyzer.class.getDeclaredMethod("dataEdge", Map.class, String.class, String.class,
                String.class, String.class, Map.class, String.class, List.class);
        data.setAccessible(true);
        Map<String, Object> edges = new TreeMap<>();
        data.invoke(null, edges, from, to, kind, "certain", at, "read", List.of("candidate"));
        Object edge = edges.values().iterator().next();
        Method json = edge.getClass().getDeclaredMethod("json"); json.setAccessible(true);
        return (Map<String, Object>) json.invoke(edge);
    }
    private static boolean edgeAt(Map<String, Object> edge, Map<String, Object> at) {
        return at.equals(edge.get("evidence")) || (edge.get("evidences") instanceof List<?> values && values.contains(at));
    }
    /** Original appendRelation, including full-list anyMatch before the first-match update. */
    @SuppressWarnings("unchecked")
    private static void goldenAppend(List<Map<String, Object>> relations, String from, String to, String kind,
                                     Map<String, Object> at) throws Exception {
        boolean existing = relations.stream().anyMatch(e -> from.equals(e.get("from")) && to.equals(e.get("to"))
                && kind.equals(e.get("kind")) && edgeAt(e, at));
        if (existing) return;
        Map<String, Object> addition = addition(from, to, kind, at);
        Optional<Map<String, Object>> old = relations.stream().filter(e -> from.equals(e.get("from"))
                && to.equals(e.get("to")) && kind.equals(e.get("kind"))).findFirst();
        if (old.isPresent()) {
            List<Map<String, Object>> points = new ArrayList<>();
            points.add((Map<String, Object>) old.get().get("evidence"));
            if (old.get().get("evidences") != null) points.addAll((List<Map<String, Object>>) old.get().get("evidences"));
            points.add(at);
            points = new ArrayList<>(new LinkedHashSet<>(points));
            points.sort(Comparator.comparing(IndexDocument::evidenceKey));
            old.get().put("evidences", points);
        } else relations.add(addition);
    }
    private static Object deepCopy(Object value, IdentityHashMap<Object, Object> seen) {
        if (seen.containsKey(value)) return seen.get(value);
        if (value instanceof Map<?, ?> map) {
            Map<Object, Object> copy = new LinkedHashMap<>(); seen.put(value, copy);
            for (var entry : map.entrySet()) copy.put(entry.getKey(), deepCopy(entry.getValue(), seen));
            return copy;
        }
        if (value instanceof List<?> list) {
            List<Object> copy = new ArrayList<>(); seen.put(value, copy);
            for (Object item : list) copy.add(deepCopy(item, seen));
            return copy;
        }
        return value;
    }
    @SuppressWarnings("unchecked")
    private static List<Map<String, Object>> graph(List<Map<String, Object>> input) {
        return (List<Map<String, Object>>) deepCopy(input, new IdentityHashMap<>());
    }
    private static Map<String, Object> at(int line) {
        return object("file", "Fixture.java", "startLine", line, "endLine", line);
    }
    private static Map<String, Object> edge(String from, String to, String kind, int line, Boolean mocked) {
        Map<String, Object> edge = object("from", from, "to", to, "kind", kind, "evidence", at(line),
                "certainty", "ambiguous", "origin", "historical", "payload", List.of("preserve"));
        if (mocked != null) edge.put("mocked", mocked);
        return edge;
    }
    private static String key(Map<String, Object> edge) {
        return edge.get("from") + "\u0000" + edge.get("to") + "\u0000" + edge.get("kind")
                + (edge.containsKey("mocked") ? "\u0000" + edge.get("mocked") : "");
    }
    private static List<String> proofs(List<Map<String, Object>> relations, String from, Map<String, Object> at) throws Exception {
        List<String> result = new ArrayList<>();
        Method relationId = CallChainAnalyzer.class.getDeclaredMethod("relationId", Map.class);
        relationId.setAccessible(true);
        for (Map<String, Object> e : relations) if (from.equals(e.get("from")) && edgeAt(e, at)
                && ("calls".equals(e.get("kind")) || "accesses".equals(e.get("kind"))))
            result.add((String) relationId.invoke(null, e));
        Collections.sort(result);
        return result;
    }
    private static void assertBuckets(List<Map<String, Object>> main, Map<Object, List<Map<String, Object>>> byFrom) {
        for (Object from : byFrom.keySet()) {
            List<Map<String, Object>> expected = main.stream().filter(e -> Objects.equals(from, e.get("from"))).toList();
            var bucket = byFrom.get(from);
            assertEquals(expected.size(), bucket.size());
            for (int i = 0; i < expected.size(); i++) assertSame(expected.get(i), bucket.get(i));
        }
    }

    @Test void independentGoldenGraphsPreserveSameMapAliasesAndEqualDistinctMaps() throws Exception {
        var shared = edge("a", "b", "calls", 1, null);
        shared.put("evidences", new ArrayList<>(List.of(at(1), at(2))));
        var equalButDistinct = graph(List.of(shared)).get(0);
        var initial = List.of(shared, equalButDistinct, shared, edge(null, "b", "calls", 1, null));
        var expected = graph(initial); var actual = graph(initial);
        assertNotSame(expected.get(0), actual.get(0));
        assertNotSame(expected.get(0).get("evidence"), actual.get(0).get("evidence"));
        assertNotSame(expected.get(0).get("evidences"), actual.get(0).get("evidences"));
        assertSame(expected.get(0), expected.get(2)); assertSame(actual.get(0), actual.get(2));
        assertNotSame(actual.get(0), actual.get(1)); assertEquals(actual.get(0), actual.get(1));
        var byFrom = index(actual);
        assertBuckets(actual, byFrom);
        var first = actual.get(0); var later = actual.get(1);
        goldenAppend(expected, "a", "b", "calls", at(3));
        append(actual, byFrom, "a", "b", "calls", at(3));
        assertEquals(expected, actual);
        assertSame(first, byFrom.get("a").get(0));
        assertTrue(edgeAt(first, at(3))); assertFalse(edgeAt(later, at(3)));
        assertEquals(2, proofs(byFrom.get("a"), "a", at(3)).size()); // Aliased duplicate proofs are not deduplicated.
        assertEquals(proofs(expected, "a", at(3)), proofs(byFrom.get("a"), "a", at(3)));
    }

    @Test void laterMockedVariantEvidenceWinsBeforeAnyFirstMatchUpdate() throws Exception {
        var initial = List.of(edge("a", "b", "calls", 1, true), edge("other", "b", "calls", 2, null),
                edge("a", "b", "calls", 2, false), edge("a", "b", "calls", 3, null));
        var expected = graph(initial); var actual = graph(initial); var byFrom = index(actual);
        var first = actual.get(0);
        goldenAppend(expected, "a", "b", "calls", at(2)); append(actual, byFrom, "a", "b", "calls", at(2));
        assertEquals(expected, actual); assertFalse(first.containsKey("evidences"));
        assertSame(first, actual.get(0)); assertEquals(4, actual.size());
        goldenAppend(expected, "a", "b", "calls", at(4)); append(actual, byFrom, "a", "b", "calls", at(4));
        assertEquals(expected, actual); assertTrue(edgeAt(first, at(4)));
        assertFalse(actual.get(2).containsKey("evidences")); assertFalse(actual.get(3).containsKey("evidences"));
        assertEquals(Boolean.TRUE, first.get("mocked")); assertEquals("historical", first.get("origin"));
        assertBuckets(actual, byFrom);
    }

    @Test void newEdgesBecomeVisibleToFreshBucketProofsAndRepeatedAppends() throws Exception {
        List<Map<String, Object>> expected = new ArrayList<>(), actual = new ArrayList<>();
        var byFrom = index(actual);
        assertTrue(byFrom.getOrDefault("new", List.of()).isEmpty());
        goldenAppend(expected, "new", "target", "calls", at(3));
        append(actual, byFrom, "new", "target", "calls", at(3));
        assertSame(actual.get(0), byFrom.get("new").get(0));
        assertEquals(proofs(expected, "new", at(3)), proofs(byFrom.getOrDefault("new", List.of()), "new", at(3)));
        assertEquals(1, proofs(byFrom.get("new"), "new", at(3)).size());
        for (int line : List.of(3, 2, 2, 1)) {
            goldenAppend(expected, "new", "target", "calls", at(line));
            append(actual, byFrom, "new", "target", "calls", at(line));
        }
        assertEquals(expected, actual); assertEquals(1, actual.size()); assertBuckets(actual, byFrom);
    }

    @Test void randomDynamicSequencesMatchOriginalGlobalScansAfterEveryOperation() throws Exception {
        Random random = new Random(0xF20B);
        for (int trial = 0; trial < 60; trial++) {
            List<Map<String, Object>> initial = new ArrayList<>();
            for (int i = 0; i < 20; i++) {
                if (i > 0 && random.nextInt(5) == 0) initial.add(initial.get(random.nextInt(initial.size())));
                else {
                    int mocked = random.nextInt(3);
                    initial.add(edge("f" + random.nextInt(4), "t" + random.nextInt(3),
                            random.nextBoolean() ? "calls" : "accesses", 1 + random.nextInt(5), mocked == 0 ? null : mocked == 1));
                }
            }
            var expected = graph(initial); var actual = graph(initial); var byFrom = index(actual);
            for (int operation = 0; operation < 35; operation++) {
                String from = "f" + random.nextInt(5), to = "t" + random.nextInt(4);
                String kind = random.nextBoolean() ? "calls" : "accesses";
                var at = at(1 + random.nextInt(8));
                goldenAppend(expected, from, to, kind, at); append(actual, byFrom, from, to, kind, new LinkedHashMap<>(at));
                assertEquals(expected, actual, "trial " + trial + " operation " + operation);
                assertBuckets(actual, byFrom);
                assertEquals(proofs(expected, from, at), proofs(byFrom.getOrDefault(from, List.of()), from, at));
                assertEquals(expected.stream().anyMatch(e -> from.equals(e.get("from")) && to.equals(e.get("to"))
                                && kind.equals(e.get("kind")) && edgeAt(e, at)),
                        byFrom.getOrDefault(from, List.of()).stream().anyMatch(e -> from.equals(e.get("from"))
                                && to.equals(e.get("to")) && kind.equals(e.get("kind")) && edgeAt(e, at)));
            }
            expected.sort(Comparator.comparing(RelationFromIndexTest::key));
            actual.sort(Comparator.comparing(RelationFromIndexTest::key));
            assertEquals(expected, actual); // Bucket lifetime ends before the original final sort.
        }
    }
}
