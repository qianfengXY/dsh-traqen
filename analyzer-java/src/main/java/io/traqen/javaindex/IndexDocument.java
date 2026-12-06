package io.traqen.javaindex;

import com.fasterxml.jackson.databind.ObjectMapper;
import com.fasterxml.jackson.databind.SerializationFeature;
import java.io.IOException;
import java.util.*;

/** Stable, language-neutral JSON values. No clock, locale or host paths enter the document. */
public final class IndexDocument {
    private static final ObjectMapper JSON = new ObjectMapper().enable(SerializationFeature.INDENT_OUTPUT);
    private IndexDocument() { }

    public static LinkedHashMap<String, Object> object(Object... pairs) {
        LinkedHashMap<String, Object> result = new LinkedHashMap<>();
        for (int i = 0; i < pairs.length; i += 2) result.put((String) pairs[i], pairs[i + 1]);
        return result;
    }

    public static byte[] bytes(Map<String, Object> document) throws IOException {
        return (JSON.writeValueAsString(document).replace("\r\n", "\n") + "\n")
                .getBytes(java.nio.charset.StandardCharsets.UTF_8);
    }

    static String evidenceKey(Map<String, Object> e) {
        return e.get("file") + "\u0000" + String.format(Locale.ROOT, "%010d:%010d", e.get("startLine"), e.get("endLine"));
    }

    static Map<String, Object> document(String repo, String commit, List<String> roots,
                                      List<Map<String, Object>> nodes, List<Map<String, Object>> edges,
                                      List<Map<String, Object>> diagnostics) {
        return object("schemaVersion", "0.11.0", "source", object("repo", repo, "commit", commit, "scanRoots", roots),
                "analyzer", object("name", "traqen-analyzer-java", "version", "0.11.1"),
                "nodes", nodes, "edges", edges, "diagnostics", diagnostics);
    }
}
