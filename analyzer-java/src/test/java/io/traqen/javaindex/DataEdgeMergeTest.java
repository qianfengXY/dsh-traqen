package io.traqen.javaindex;

import java.lang.reflect.Constructor;
import java.lang.reflect.Field;
import java.lang.reflect.Method;
import java.util.*;
import org.junit.jupiter.api.Test;
import static io.traqen.javaindex.IndexDocument.object;
import static org.junit.jupiter.api.Assertions.*;

/** Pure serialization fixtures: no parsing, solver or analyzer run. */
class DataEdgeMergeTest {
    private static String base(Map<String, Object> edge) {
        return edge.get("from") + "\u0000" + edge.get("to") + "\u0000" + edge.get("kind");
    }
    private static String key(Map<String, Object> edge) {
        return base(edge) + (edge.containsKey("mocked") ? "\u0000" + edge.get("mocked") : "");
    }
    private static Map<String, Object> original(String from, String to, String kind, Boolean mocked) {
        Map<String, Object> edge = object("from", from, "to", to, "kind", kind, "origin", "historical",
                "certainty", "ambiguous", "extra", object("preserve", List.of(1, 2, 3)));
        if (mocked != null) edge.put("mocked", mocked);
        return edge;
    }
    private static Map<String, Object> at(int line) {
        return object("file", "Fixture.java", "startLine", line, "endLine", line);
    }
    private static void add(Map<String, Object> output, String from, String to, String kind, int line) throws Exception {
        Method method = CallChainAnalyzer.class.getDeclaredMethod("dataEdge", Map.class, String.class, String.class,
                String.class, String.class, Map.class, String.class, List.class);
        method.setAccessible(true);
        method.invoke(null, output, from, to, kind, "certain", at(line), "select", List.of("candidate"));
    }
    private static void empty(Map<String, Object> output, String from, String to, String kind) throws Exception {
        Class<?> edge = Class.forName("io.traqen.javaindex.CallChainAnalyzer$Edge");
        Constructor<?> constructor = edge.getDeclaredConstructor(String.class, String.class, String.class, String.class, String.class);
        constructor.setAccessible(true);
        output.putIfAbsent(from + "\u0000" + to + "\u0000" + kind,
                constructor.newInstance(from, to, kind, "derived", "certain"));
    }
    private static boolean hasEvidence(Object edge) throws Exception {
        Field field = edge.getClass().getDeclaredField("evidences");
        field.setAccessible(true);
        return !((Map<?, ?>) field.get(edge)).isEmpty();
    }
    @SuppressWarnings("unchecked")
    private static Map<String, Object> json(Object edge) throws Exception {
        Method method = edge.getClass().getDeclaredMethod("json");
        method.setAccessible(true);
        return (Map<String, Object>) method.invoke(edge);
    }
    @SuppressWarnings("unchecked")
    private static List<Map<String, Object>> merge(Map<String, Map<String, Object>> old, Map<String, Object> output,
                                                  Set<String> removed) throws Exception {
        Method method = CallChainAnalyzer.class.getDeclaredMethod("mergeDataEdges", Map.class, Map.class, Set.class);
        method.setAccessible(true);
        return (List<Map<String, Object>>) method.invoke(null, old, output, removed);
    }
    /** The original nested removeIf algorithm, retained verbatim in behavior as the golden oracle. */
    private static List<Map<String, Object>> golden(Map<String, Map<String, Object>> old, Map<String, Object> output,
                                                   Set<String> removed) throws Exception {
        List<Map<String, Object>> relations = new ArrayList<>();
        for (var entry : old.entrySet()) if (!removed.contains(entry.getKey())) relations.add(entry.getValue());
        for (var entry : output.entrySet()) if (hasEvidence(entry.getValue())) {
            relations.removeIf(value -> base(value).equals(entry.getKey()));
            relations.add(json(entry.getValue()));
        }
        relations.sort(Comparator.comparing(DataEdgeMergeTest::key));
        return relations;
    }
    @SafeVarargs
    private static Map<String, Map<String, Object>> originals(Map<String, Object>... edges) {
        Map<String, Map<String, Object>> result = new LinkedHashMap<>();
        for (var edge : edges) result.put(key(edge), edge);
        return result;
    }

    @Test void emptyEvidenceDoesNotReplaceAnyMockedVariant() throws Exception {
        var absent = original("a", "b", "calls", null);
        var yes = original("a", "b", "calls", true);
        var no = original("a", "b", "calls", false);
        var old = originals(yes, absent, no);
        Map<String, Object> output = new LinkedHashMap<>();
        empty(output, "a", "b", "calls");
        var result = merge(old, output, Set.of());
        assertEquals(golden(old, output, Set.of()), result);
        assertEquals(3, result.size());
        for (var edge : result) assertSame(old.get(key(edge)), edge);
    }

    @Test void removedUsesFullKeyRatherThanRemovingAllVariants() throws Exception {
        var absent = original("a", "b", "calls", null);
        var yes = original("a", "b", "calls", true);
        var no = original("a", "b", "calls", false);
        var old = originals(absent, yes, no);
        var result = merge(old, Map.of(), Set.of(key(yes)));
        assertEquals(List.of(absent, no), result);
        result = merge(old, Map.of(), Set.of(key(absent)));
        assertEquals(List.of(no, yes), result);
    }

    @Test void replacementUsesBaseButPreservesOtherKindsAndCompleteObjects() throws Exception {
        var absent = original("a", "b", "calls", null);
        var yes = original("a", "b", "calls", true);
        var no = original("a", "b", "calls", false);
        var untouched = original("a", "b", "accesses", true);
        var old = originals(absent, yes, no, untouched);
        Map<String, Object> output = new LinkedHashMap<>();
        add(output, "a", "b", "calls", 2);
        add(output, "a", "b", "calls", 1);
        var result = merge(old, output, Set.of(key(no)));
        assertEquals(golden(old, output, Set.of(key(no))), result);
        assertEquals(2, result.size());
        assertSame(untouched, result.get(0));
        assertEquals(json(output.values().iterator().next()), result.get(1));
        assertEquals(2, ((List<?>) result.get(1).get("evidences")).size());
        assertEquals(4, old.size());
    }

    @Test void dataEdgeEntryKeyEqualsJsonBaseEvenWithAdditionalEdgeFlags() throws Exception {
        Map<String, Object> output = new LinkedHashMap<>();
        add(output, "z", "target", "calls", 3);
        add(output, "a", "target", "accesses", 4);
        for (var entry : output.entrySet()) {
            Field mocked = entry.getValue().getClass().getDeclaredField("mocked");
            mocked.setAccessible(true); mocked.set(entry.getValue(), true);
            Field async = entry.getValue().getClass().getDeclaredField("async");
            async.setAccessible(true); async.setBoolean(entry.getValue(), true);
            assertEquals(entry.getKey(), base(json(entry.getValue())));
        }
        var result = merge(Map.of(), output, Set.of());
        assertEquals(golden(Map.of(), output, Set.of()), result);
        assertEquals("a", result.get(0).get("from")); // Original edgeKey sort is retained.
        assertEquals(Boolean.TRUE, result.get(1).get("async"));
    }

    @Test void randomizedSmallGraphsMatchTheOriginalNestedAlgorithm() throws Exception {
        Random random = new Random(0x788E);
        for (int trial = 0; trial < 300; trial++) {
            Map<String, Map<String, Object>> old = new LinkedHashMap<>();
            for (int i = 0; i < 40; i++) {
                int variant = random.nextInt(3);
                var edge = original("f" + random.nextInt(5), "t" + random.nextInt(5),
                        random.nextBoolean() ? "calls" : "accesses", variant == 0 ? null : variant == 1);
                edge.put("payload", List.of(trial, i));
                old.put(key(edge), edge);
            }
            Set<String> removed = new HashSet<>();
            for (String key : old.keySet()) if (random.nextInt(5) == 0) removed.add(key);
            removed.add("nonexistent\u0000key\u0000calls");
            Map<String, Object> output = new LinkedHashMap<>();
            for (int i = 0; i < 25; i++) {
                String from = "f" + random.nextInt(5), to = "t" + random.nextInt(5);
                String kind = random.nextBoolean() ? "calls" : "accesses";
                if (random.nextInt(4) == 0) empty(output, from, to, kind);
                else add(output, from, to, kind, i + 1);
            }
            assertEquals(golden(old, output, removed), merge(old, output, removed), "trial " + trial);
        }
    }
}
