package io.traqen.javaindex;

import com.fasterxml.jackson.annotation.JsonValue;
import org.junit.jupiter.api.Test;
import org.junit.jupiter.api.io.TempDir;

import java.io.FilterOutputStream;
import java.io.IOException;
import java.nio.file.Files;
import java.nio.file.Path;
import java.util.List;
import java.util.Map;

import static org.junit.jupiter.api.Assertions.*;

/** Tests only owned temporary output files and injected failures, never the analyzer. */
final class MainStreamingOutputTest {
    @TempDir Path directory;

    private void assertNoTemporaryFiles() throws IOException {
        try (var files = Files.list(directory)) {
            assertFalse(files.anyMatch(path -> path.getFileName().toString().startsWith(".traqen-")));
        }
    }

    @Test void graphAndProofDocumentsUseAtomicStreamAndMatchOldBytes() throws Exception {
        for (Map<String, Object> document : List.of(
                IndexDocument.document("owned", "a".repeat(40), List.of("src/main/java"),
                        List.of(IndexDocument.object("id", "😀", "nullable", null)), List.of(), List.of()),
                IndexDocument.object("proofs", List.of(IndexDocument.object("kind", "resolved",
                        "typeEvidence", List.of("中文", "a\r\nb"), "receiverBinding", null))))) {
            Path output = directory.resolve("output.json");
            Files.writeString(output, "old target");
            Main.writeAtomically(output, document);
            assertArrayEquals(IndexDocument.bytes(document), Files.readAllBytes(output));
            assertNoTemporaryFiles();
        }
    }

    @Test void byteArrayAtomicApiRemainsCompatible() throws Exception {
        Path output = directory.resolve("bytes.json");
        byte[] bytes = {0, 1, 2, 13, 10, -1};
        Main.writeAtomically(output, bytes);
        assertArrayEquals(bytes, Files.readAllBytes(output));
        assertNoTemporaryFiles();
    }

    @Test void partialWriteFailureDoesNotReplaceExistingTargetOrLeaveTemporary() throws Exception {
        Path output = directory.resolve("output.json");
        Files.writeString(output, "old target");
        IOException failure = assertThrows(IOException.class, () -> Main.writeAtomically(output, stream -> {
            stream.write("partial temporary bytes".getBytes(java.nio.charset.StandardCharsets.UTF_8));
            throw new IOException("owned injected partial-write failure");
        }));
        assertEquals("owned injected partial-write failure", failure.getMessage());
        assertEquals("old target", Files.readString(output));
        assertNoTemporaryFiles();
    }

    @Test void partialWriteFailureDoesNotCreateMissingTarget() throws Exception {
        Path output = directory.resolve("missing.json");
        assertThrows(IOException.class, () -> Main.writeAtomically(output, stream -> {
            stream.write(42);
            throw new IOException("owned failure");
        }));
        assertFalse(Files.exists(output));
        assertNoTemporaryFiles();
    }

    public static final class BrokenValue {
        @JsonValue public String value() throws IOException { throw new IOException("owned serialization failure"); }
    }

    @Test void serializationFailureAfterLargePrefixKeepsTargetAndCleansTemporary() throws Exception {
        Path output = directory.resolve("output.json");
        Files.writeString(output, "old target");
        Map<String, Object> document = IndexDocument.object("largePrefix", "中文😀".repeat(20000),
                "broken", new BrokenValue());
        assertThrows(IOException.class, () -> Main.writeAtomically(output, document));
        assertEquals("old target", Files.readString(output));
        assertNoTemporaryFiles();
    }

    @Test void streamFlushFailureKeepsTargetAndCleansTemporary() throws Exception {
        Path output = directory.resolve("output.json");
        Files.writeString(output, "old target");
        assertThrows(IOException.class, () -> Main.writeAtomically(output, stream ->
                IndexDocument.write(IndexDocument.object("large", "x".repeat(30000)), new FilterOutputStream(stream) {
                    @Override public void flush() throws IOException { throw new IOException("owned flush failure"); }
                })));
        assertEquals("old target", Files.readString(output));
        assertNoTemporaryFiles();
    }

    @Test void eagerProofSerializationFailurePreservesIndexMetricsAndProofTargets() throws Exception {
        Path index = directory.resolve("index.json"), metrics = directory.resolve("metrics.json"),
                proof = directory.resolve("proof.json");
        for (Path path : List.of(index, metrics, proof)) Files.writeString(path, "old target");
        assertThrows(IOException.class, () -> {
            try (Main.StagedOutput stagedProof = new Main.StagedOutput(proof)) {
                stagedProof.write(IndexDocument.object("prefix", "x".repeat(30000), "proofs", new BrokenValue()));
                Main.writeAtomically(index, IndexDocument.object("newIndex", true));
                Main.writeAtomically(metrics, IndexDocument.object("newMetrics", true));
                stagedProof.replace();
            }
        });
        for (Path path : List.of(index, metrics, proof)) assertEquals("old target", Files.readString(path));
        assertNoTemporaryFiles();
    }

    @Test void laterIndexFailureCleansAlreadySerializedProofWithoutReplacingEitherTarget() throws Exception {
        Path index = directory.resolve("index.json"), proof = directory.resolve("proof.json");
        Files.writeString(index, "old index");
        Files.writeString(proof, "old proof");
        assertThrows(IOException.class, () -> {
            try (Main.StagedOutput stagedProof = new Main.StagedOutput(proof)) {
                stagedProof.write(IndexDocument.object("proofs", List.of("owned proof")));
                assertEquals("old proof", Files.readString(proof));
                try (var files = Files.list(directory)) {
                    assertEquals(1L, files.filter(path -> path.getFileName().toString().startsWith(".traqen-")).count());
                }
                Main.writeAtomically(index, IndexDocument.object("prefix", "x".repeat(30000), "broken", new BrokenValue()));
                stagedProof.replace();
            }
        });
        assertEquals("old index", Files.readString(index));
        assertEquals("old proof", Files.readString(proof));
        assertNoTemporaryFiles();
    }

    public static final class CountingValue {
        int serializations;
        @JsonValue public String value() { serializations++; return "owned proof"; }
    }

    @Test void proofIsSerializedOnceAndOnlyReplacedAfterIndexAndMetrics() throws Exception {
        Path index = directory.resolve("index.json"), metrics = directory.resolve("metrics.json"),
                proof = directory.resolve("proof.json");
        for (Path path : List.of(index, metrics, proof)) Files.writeString(path, "old target");
        CountingValue value = new CountingValue();
        Map<String, Object> newIndex = IndexDocument.object("newIndex", true),
                newMetrics = IndexDocument.object("newMetrics", true);
        try (Main.StagedOutput stagedProof = new Main.StagedOutput(proof)) {
            stagedProof.write(IndexDocument.object("proofs", value));
            assertEquals(1, value.serializations);
            for (Path path : List.of(index, metrics, proof)) assertEquals("old target", Files.readString(path));
            Main.writeAtomically(index, newIndex);
            assertEquals("old target", Files.readString(metrics));
            assertEquals("old target", Files.readString(proof));
            Main.writeAtomically(metrics, newMetrics);
            assertEquals("old target", Files.readString(proof));
            stagedProof.replace();
        }
        assertEquals(1, value.serializations);
        assertArrayEquals(IndexDocument.bytes(newIndex), Files.readAllBytes(index));
        assertArrayEquals(IndexDocument.bytes(newMetrics), Files.readAllBytes(metrics));
        assertArrayEquals(IndexDocument.bytes(IndexDocument.object("proofs", "owned proof")), Files.readAllBytes(proof));
        assertNoTemporaryFiles();
    }

    @Test void replacementFailureCleansTemporaryAndPreservesDestinationDirectory() throws Exception {
        Path output = Files.createDirectory(directory.resolve("occupied"));
        Path child = output.resolve("keep.txt");
        Files.writeString(child, "owned contents");
        assertThrows(IOException.class, () -> Main.writeAtomically(output, IndexDocument.object("new", true)));
        assertEquals("owned contents", Files.readString(child));
        assertNoTemporaryFiles();
    }
}
