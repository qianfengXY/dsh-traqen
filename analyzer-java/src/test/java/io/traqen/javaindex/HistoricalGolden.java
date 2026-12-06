package io.traqen.javaindex;

import java.io.IOException;
import java.nio.charset.StandardCharsets;
import java.nio.file.Files;
import java.nio.file.Path;
import java.util.*;
import com.fasterxml.jackson.databind.ObjectMapper;
import static org.junit.jupiter.api.Assertions.*;

/** Keeps committed 0.7 goldens intact; actuals project only additive facts and explicit T41 exceptions. */
final class HistoricalGolden {
    private HistoricalGolden() {}

    static byte[] currentBytes(Path path) throws IOException {
        byte[] original = Files.readAllBytes(path);
        String text = new String(original, StandardCharsets.UTF_8);
        assertArrayEquals(original, text.getBytes(StandardCharsets.UTF_8), path + ": exact UTF-8 round trip");
        text = replaceOnce(text, "\"schemaVersion\" : \"0.7\"", "\"schemaVersion\" : \"0.11.0\"", path);
        text = replaceOnce(text, "\"version\" : \"0.7.0\"", "\"version\" : \"0.11.1\"", path);
        // No JSON parse/reserialization: graph bytes, key order, whitespace and LF stay exact.
        return text.getBytes(StandardCharsets.UTF_8);
    }

    /** Strip additive facts and collapse only the explicit T41 topology/SQL exceptions. */
    @SuppressWarnings("unchecked")
    static Map<String, Object> legacy(Map<String, Object> document) {
        Map<String, Object> result = new LinkedHashMap<>(document);
        List<Map<String, Object>> nodes = new ArrayList<>();
        Set<String> operations = new HashSet<>();
        Map<String, Map<String, Object>> sql = new TreeMap<>();
        List<Map<String, Object>> diagnostics = new ArrayList<>((List<Map<String, Object>>) document.get("diagnostics"));
        for (Map<String, Object> node : (List<Map<String, Object>>) document.get("nodes")) {
            if ("data_operation".equals(node.get("kind"))) { operations.add((String) node.get("id")); continue; }
            Map<String, Object> copy = new LinkedHashMap<>(node);
            copy.remove("apiDoc"); copy.remove("dataOperation"); copy.remove("defaultValue"); copy.remove("unresolvedCalls"); nodes.add(copy);
            Map<String, Object> fact = (Map<String, Object>) node.get("dataOperation");
            if (fact != null && fact.containsKey("sql") && "annotation-sql".equals(fact.get("style"))) {
                sql.put((String) node.get("id"), fact);
                diagnostics.add(IndexDocument.object("code", "SQL_NOT_ANALYZED", "message", "Mapper SQL annotation was not analyzed.", "evidence", fact.get("evidence")));
            }
        }
        List<Map<String, Object>> original = (List<Map<String, Object>>) document.get("edges");
        SortedMap<String, Map<String, Object>> edges = new TreeMap<>();
        for (Map<String, Object> edge : original) {
            if (operations.contains(edge.get("from")) || operations.contains(edge.get("to"))) continue;
            Map<String, Object> copy = new LinkedHashMap<>(edge);
            if ("accesses".equals(edge.get("kind")) && sql.containsKey(edge.get("from"))) {
                copy.put("certainty", "unresolved"); copy.put("operation", "unknown");
            }
            edges.put(edgeKey(copy), copy);
        }
        for (Map<String, Object> call : original) if ("calls".equals(call.get("kind")) && operations.contains(call.get("to")))
            for (Map<String, Object> access : original) if ("accesses".equals(access.get("kind")) && access.get("from").equals(call.get("to"))) {
                Map<String, Object> copy = IndexDocument.object("from", call.get("from"), "to", access.get("to"), "kind", "accesses",
                        "origin", access.get("origin"), "certainty", access.get("certainty"), "evidence", call.get("evidence"), "operation", access.get("operation"));
                if (call.containsKey("evidences")) copy.put("evidences", call.get("evidences"));
                if (access.containsKey("resolution")) { copy.put("resolution", access.get("resolution")); copy.put("candidates", access.get("candidates")); }
                Map<String, Object> previous = edges.get(edgeKey(copy));
                edges.put(edgeKey(copy), previous == null ? copy : mergeAccess(previous, copy));
            }
        diagnostics = diagnostics.stream().map(d -> { Map<String, Object> copy = new LinkedHashMap<>(d);
            copy.remove("category"); copy.remove("sourceMethod"); copy.remove("filled"); copy.remove("edgeIds"); return copy;
        }).collect(java.util.stream.Collectors.toCollection(ArrayList::new));
        diagnostics.sort(Comparator.comparing((Map<String, Object> d) -> (String) ((Map<String, Object>) d.get("evidence")).get("file"))
                .thenComparingInt(d -> ((Number) ((Map<String, Object>) d.get("evidence")).get("startLine")).intValue())
                .thenComparing(d -> (String) d.get("code")).thenComparing(d -> (String) d.get("message")));
        result.put("nodes", nodes); result.put("edges", new ArrayList<>(edges.values())); result.put("diagnostics", diagnostics);
        return result;
    }
    private static String edgeKey(Map<String, Object> edge) {
        return edge.get("from") + "\u0000" + edge.get("to") + "\u0000" + edge.get("kind")
                + (edge.containsKey("mocked") ? "\u0000" + edge.get("mocked") : "");
    }
    @SuppressWarnings("unchecked")
    private static Map<String, Object> mergeAccess(Map<String, Object> left, Map<String, Object> right) {
        SortedMap<String, Map<String, Object>> evidence = new TreeMap<>();
        SortedSet<String> operations = new TreeSet<>(), candidates = new TreeSet<>();
        for (Map<String, Object> edge : List.of(left, right)) {
            List<Map<String, Object>> sites = edge.containsKey("evidences") ? (List<Map<String, Object>>) edge.get("evidences") : List.of((Map<String, Object>) edge.get("evidence"));
            for (Map<String, Object> site : sites) evidence.put(IndexDocument.evidenceKey(site), site);
            if (edge.containsKey("operations")) operations.addAll((List<String>) edge.get("operations")); else operations.add((String) edge.get("operation"));
            if (edge.containsKey("candidates")) candidates.addAll((List<String>) edge.get("candidates"));
        }
        Map<String, Object> result = IndexDocument.object("from", left.get("from"), "to", left.get("to"), "kind", "accesses", "origin", left.get("origin"),
                "certainty", left.get("certainty"), "evidence", evidence.get(evidence.firstKey()), "operation", operations.size() == 1 ? operations.first() : "unknown");
        if (evidence.size() > 1) result.put("evidences", new ArrayList<>(evidence.values()));
        if (operations.size() > 1) result.put("operations", new ArrayList<>(operations));
        if (!candidates.isEmpty()) { result.put("resolution", "overload_independent"); result.put("candidates", new ArrayList<>(candidates)); }
        return result;
    }

    @SuppressWarnings("unchecked")
    static byte[] legacyBytes(byte[] document) throws IOException {
        return legacyBytes(new ObjectMapper().readValue(document, LinkedHashMap.class));
    }

    static byte[] legacyBytes(Map<String, Object> document) throws IOException {
        return IndexDocument.bytes(legacy(document));
    }

    private static String replaceOnce(String text, String historical, String current, Path path) {
        int first = text.indexOf(historical);
        assertTrue(first >= 0, path + ": missing historical version literal " + historical);
        assertEquals(first, text.lastIndexOf(historical), path + ": duplicate historical version literal " + historical);
        return text.replace(historical, current);
    }
}
