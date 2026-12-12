package io.traqen.javaindex;

import com.fasterxml.jackson.core.JsonGenerator;
import com.fasterxml.jackson.core.util.DefaultIndenter;
import com.fasterxml.jackson.core.util.DefaultPrettyPrinter;
import com.fasterxml.jackson.databind.ObjectMapper;
import com.fasterxml.jackson.databind.SerializationFeature;
import org.junit.jupiter.api.Test;

import java.io.ByteArrayOutputStream;
import java.io.IOException;
import java.io.OutputStream;
import java.io.StringWriter;
import java.nio.charset.StandardCharsets;
import java.util.ArrayList;
import java.util.List;
import java.util.Map;

import static org.junit.jupiter.api.Assertions.*;

/** Owned synthetic values only; no analyzer, source compilation, corpus or external processes. */
final class IndexDocumentStreamingTest {
    private static byte[] legacy(Map<String, Object> document) throws IOException {
        return (new ObjectMapper().enable(SerializationFeature.INDENT_OUTPUT)
                .writeValueAsString(document).replace("\r\n", "\n") + "\n")
                .getBytes(StandardCharsets.UTF_8);
    }

    private static byte[] streamed(Map<String, Object> document) throws IOException {
        ByteArrayOutputStream output = new ByteArrayOutputStream();
        IndexDocument.write(document, output);
        return output.toByteArray();
    }

    @Test void largeOrderedGraphMatchesLegacyAndPublicBytesExactly() throws Exception {
        List<Map<String, Object>> nodes = new ArrayList<>(), edges = new ArrayList<>();
        String text = "中文 café Ελληνικά العربية 😀 𝄞 e\u0301 \" \\ \t \b \f \r\n \r \n \u0000";
        for (int i = 0; i < 1800; i++) {
            nodes.add(IndexDocument.object("id", "node-" + i, "name", text.repeat(12), "optional", null,
                    "nested", IndexDocument.object("z", i, "a", List.of(true, false, List.of()), "empty", Map.of())));
            edges.add(IndexDocument.object("from", "node-" + i, "to", "node-" + (i + 1),
                    "receiverBinding", IndexDocument.object("kind", "exact", "evidence", List.of(text, "tail"))));
        }
        Map<String, Object> document = IndexDocument.document("本地仓库", "a".repeat(40),
                List.of("src/main/java", "模块/src/main/java"), nodes, edges,
                List.of(IndexDocument.object("message", text, "value", null)));
        byte[] expected = legacy(document);
        assertArrayEquals(expected, IndexDocument.bytes(document), "existing public API");
        assertArrayEquals(expected, streamed(document), "streamed graph bytes and field order");
        assertEquals('\n', expected[expected.length - 1]);
        assertNotEquals('\n', expected[expected.length - 2]);
        String json = new String(expected, StandardCharsets.UTF_8);
        assertTrue(json.contains("\\r\\n"), "text CRLF must remain JSON escapes");
        assertFalse(json.contains("\r"));
    }

    @Test void surrogatePairsAndMalformedSurrogatesAcrossEncoderAndGeneratorBuffers() throws Exception {
        for (int size : new int[]{0, 1, 3997, 3998, 3999, 4000, 4001, 7998, 8191, 8192, 16383}) {
            Map<String, Object> document = IndexDocument.object("😀key", "x".repeat(size) + "😀𝄞",
                    "unpairedHigh", "x".repeat(size) + '\ud800' + "end",
                    "unpairedLow", "x".repeat(size) + '\udc00',
                    "adjacent", "\ud800\ud800\udc00\udc00", "nullable", null);
            assertArrayEquals(legacy(document), streamed(document), "padding=" + size);
            assertArrayEquals(legacy(document), IndexDocument.bytes(document));
        }
        assertArrayEquals(legacy(IndexDocument.object()), streamed(IndexDocument.object()));
        assertArrayEquals(legacy(null), streamed(null));
    }

    @Test void normalizerMatchesStringReplaceAtEveryChunkBoundaryIncludingFlushes() throws Exception {
        String original = "\r\nstart\r\n\r\r\n中😀\nend\r";
        for (int split = 0; split <= original.length(); split++) {
            StringWriter output = new StringWriter();
            try (var normalizer = new IndexDocument.CrLfNormalizingWriter(output)) {
                normalizer.write(original.substring(0, split));
                normalizer.flush(); // A flush must not consume a pending CR.
                normalizer.write(new char[0], 0, 0);
                normalizer.write(original.substring(split));
            }
            assertEquals(original.replace("\r\n", "\n"), output.toString(), "split=" + split);
        }
        StringWriter output = new StringWriter();
        try (var normalizer = new IndexDocument.CrLfNormalizingWriter(output)) {
            for (char value : original.toCharArray()) { normalizer.write(value); normalizer.flush(); }
        }
        assertEquals(original.replace("\r\n", "\n"), output.toString());
    }

    @Test void normalizesCrLfSplitAcrossInternalStringBuffer() throws Exception {
        String original = "x".repeat(1023) + "\r\n" + "中".repeat(8190) + "\r\nend\r";
        StringWriter output = new StringWriter();
        try (var normalizer = new IndexDocument.CrLfNormalizingWriter(output)) {
            normalizer.write(original);
        }
        assertEquals(original.replace("\r\n", "\n"), output.toString());
    }

    @Test void windowsPrettyPrinterIsNormalizedWithoutTouchingEscapedText() throws Exception {
        Map<String, Object> document = IndexDocument.object("text", "a\r\nb\rc\nd",
                "nested", IndexDocument.object("second", null, "first", List.of(1, 2)));
        ObjectMapper mapper = new ObjectMapper().enable(SerializationFeature.INDENT_OUTPUT);
        DefaultPrettyPrinter printer = new DefaultPrettyPrinter()
                .withObjectIndenter(new DefaultIndenter("  ", "\r\n"));
        String expected = mapper.writer(printer).writeValueAsString(document).replace("\r\n", "\n") + "\n";
        StringWriter output = new StringWriter();
        try (var normalizer = new IndexDocument.CrLfNormalizingWriter(output)) {
            try (JsonGenerator generator = mapper.getFactory().createGenerator(normalizer)) {
                generator.disable(JsonGenerator.Feature.AUTO_CLOSE_TARGET);
                mapper.writer(printer).writeValue(generator, document);
            }
            normalizer.write('\n');
        }
        assertEquals(expected, output.toString());
        assertTrue(output.toString().contains("a\\r\\nb\\rc\\nd"));
    }

    @Test void callerStreamRemainsOpenOnSuccessAndWriteFailure() throws Exception {
        class Borrowed extends ByteArrayOutputStream {
            boolean closed;
            @Override public void close() { closed = true; }
        }
        Borrowed output = new Borrowed();
        IndexDocument.write(IndexDocument.object("value", "😀"), output);
        assertFalse(output.closed);
        output.write('!');
        assertEquals('!', output.toByteArray()[output.size() - 1]);

        boolean[] closed = {false};
        OutputStream failing = new OutputStream() {
            @Override public void write(int value) throws IOException { throw new IOException("owned write failure"); }
            @Override public void close() { closed[0] = true; }
        };
        assertThrows(IOException.class, () -> IndexDocument.write(IndexDocument.object("value", "x".repeat(30000)), failing));
        assertFalse(closed[0]);
    }
}
