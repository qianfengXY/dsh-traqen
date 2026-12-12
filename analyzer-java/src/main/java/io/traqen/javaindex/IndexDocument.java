package io.traqen.javaindex;

import com.fasterxml.jackson.core.JsonGenerator;
import com.fasterxml.jackson.databind.ObjectMapper;
import com.fasterxml.jackson.databind.SerializationFeature;
import java.io.IOException;
import java.io.FilterOutputStream;
import java.io.OutputStream;
import java.io.OutputStreamWriter;
import java.io.Writer;
import java.nio.charset.StandardCharsets;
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

    /** Writes the same UTF-8 bytes as {@link #bytes}, without closing the caller's stream. */
    public static void write(Map<String, Object> document, OutputStream output) throws IOException {
        // Keep Jackson's character generator, as used by writeValueAsString: the UTF-8
        // generator can encode/escape surrogate pairs differently. OutputStreamWriter
        // also uses the same malformed-surrogate replacement as String.getBytes(UTF_8).
        OutputStream borrowed = new FilterOutputStream(output) {
            @Override public void write(byte[] bytes, int offset, int length) throws IOException {
                out.write(bytes, offset, length);
            }
            @Override public void close() throws IOException { flush(); }
        };
        try (Writer normalized = new CrLfNormalizingWriter(new OutputStreamWriter(borrowed, StandardCharsets.UTF_8))) {
            try (JsonGenerator generator = JSON.getFactory().createGenerator(normalized)) {
                generator.disable(JsonGenerator.Feature.AUTO_CLOSE_TARGET);
                JSON.writeValue(generator, document);
            }
            // Normalize Jackson's platform-dependent pretty-printer line separator,
            // not JSON text values (whose CR/LF have already been escaped).
            normalized.write('\n');
        }
    }

    /** Stateful across generator chunks and flushes; a lone CR must remain a CR. */
    static final class CrLfNormalizingWriter extends Writer {
        private final Writer output;
        private final char[] textBuffer = new char[1024];
        private boolean pendingCr;

        CrLfNormalizingWriter(Writer output) { this.output = output; }

        @Override public void write(char[] chars, int offset, int length) throws IOException {
            Objects.checkFromIndexSize(offset, length, chars.length);
            int end = offset + length;
            for (int i = offset; i < end;) {
                if (pendingCr) {
                    if (chars[i] != '\n') output.write('\r');
                    pendingCr = false;
                }
                int start = i;
                while (i < end && chars[i] != '\r') i++;
                if (i > start) output.write(chars, start, i - start);
                if (i < end) { pendingCr = true; i++; }
            }
        }

        @Override public void write(String text, int offset, int length) throws IOException {
            Objects.checkFromIndexSize(offset, length, text.length());
            while (length > 0) {
                int chunk = Math.min(length, textBuffer.length);
                text.getChars(offset, offset + chunk, textBuffer, 0);
                write(textBuffer, 0, chunk);
                offset += chunk;
                length -= chunk;
            }
        }

        @Override public void flush() throws IOException { output.flush(); }

        @Override public void close() throws IOException {
            if (pendingCr) { output.write('\r'); pendingCr = false; }
            output.close();
        }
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
