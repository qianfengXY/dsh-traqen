package io.traqen.javaindex;

import com.fasterxml.jackson.databind.JsonNode;
import com.fasterxml.jackson.databind.ObjectMapper;
import java.io.IOException;
import java.nio.file.*;
import java.util.*;
import org.junit.jupiter.api.Test;
import static org.junit.jupiter.api.Assertions.*;

/** CLI integration over unexecuted, synthetic Java source strings only. */
class MainTestLinkageTest {
    private Path directory() throws IOException {
        Path base = Path.of("target", "tmp").toAbsolutePath(); Files.createDirectories(base);
        return Files.createTempDirectory(base, "cli-test-linkage-");
    }
    private void put(Path root, String path, String text) throws IOException {
        Path file = root.resolve(path); Files.createDirectories(file.getParent()); Files.writeString(file, text);
    }
    private List<String> command(Path repo, Path output) {
        return new ArrayList<>(List.of("index", "--repo-root", repo.toString(), "--scan-root", "src/main/java",
                "--out", output.toString(), "--archive-commit", "a".repeat(40), "--archive-origin", "https://example.invalid/synthetic.git"));
    }
    @Test void repeatedRootsRoundTripSortedDeduplicatedAndDeterministic() throws Exception {
        Path repo = directory(), out = directory().resolve("index.json"), metrics = directory().resolve("metrics.json");
        put(repo, "src/main/java/demo/Service.java", "package demo; public class Service { public void run() {} }");
        put(repo, "src/test/java/a/A.java", "package a; import org.junit.jupiter.api.Test; class A { @Test void a() { new demo.Service().run(); } }");
        put(repo, "src/test/java/b/B.java", "package b; import org.junit.jupiter.api.Test; class B { @Test void b() { new demo.Service().run(); } }");
        List<String> args = command(repo, out);
        args.addAll(List.of("--source-root", "src/main/java", "--test-root", "src/test/java/b", "--test-root", "src/test/java/a/.",
                "--test-root", "src/test/java/a", "--metrics-out", metrics.toString()));
        Main.run(args.toArray(String[]::new));
        byte[] first = Files.readAllBytes(out), firstMetrics = Files.readAllBytes(metrics);
        ObjectMapper json = new ObjectMapper(); JsonNode doc = json.readTree(first);
        assertEquals(json.valueToTree(List.of("src/test/java/a", "src/test/java/b")), doc.path("source").path("testRoots"));
        assertEquals(3, doc.path("nodes").size()); assertEquals(2, doc.path("edges").size());
        doc.path("edges").forEach(e -> { assertEquals("exercises", e.path("kind").asText()); assertFalse(e.path("mocked").asBoolean()); });
        assertEquals(2, json.readTree(firstMetrics).path("totalCalls").asInt());
        Main.run(args.toArray(String[]::new));
        assertArrayEquals(first, Files.readAllBytes(out)); assertArrayEquals(firstMetrics, Files.readAllBytes(metrics));
    }
    @Test void testRootRequiresSourceRootAndNeverWritesPartialOutput() throws Exception {
        Path repo = directory(), output = directory().resolve("index.json");
        put(repo, "src/main/java/A.java", "class A {}");
        Files.writeString(output, "original");
        List<String> args = command(repo, output); args.addAll(List.of("--test-root", "src/test/java"));
        var error = assertThrows(IllegalArgumentException.class, () -> Main.run(args.toArray(String[]::new)));
        assertEquals("--test-root requires --source-root", error.getMessage());
        assertEquals("original", Files.readString(output));
    }
    @Test void invalidTestRootsAndLinksPreserveOutputAndMetrics() throws Exception {
        Path repo = directory(), output = directory().resolve("index.json"), metrics = directory().resolve("metrics.json");
        put(repo, "src/main/java/A.java", "class A {}");
        put(repo, "src/test/java/a/A.java", "class TestInput {}");
        Path outside = directory(); Files.createSymbolicLink(repo.resolve("src/test/java/linked"), outside);
        Files.writeString(output, "original index"); Files.writeString(metrics, "original metrics");
        for (String root : List.of("../src/test/java", "src/main/java", "target/src/test/java", "src/test/java/missing", "src/test/java/linked", "src/test/java")) {
            List<String> args = command(repo, output);
            args.addAll(List.of("--source-root", "src/main/java", "--test-root", root, "--metrics-out", metrics.toString()));
            assertThrows(IOException.class, () -> Main.run(args.toArray(String[]::new)), root);
            assertEquals("original index", Files.readString(output)); assertEquals("original metrics", Files.readString(metrics));
        }
    }
    @Test void absentTestRootOmitsMetadataAndLeavesTestSourceUnread() throws Exception {
        Path repo = directory(), output = directory().resolve("index.json");
        put(repo, "src/main/java/A.java", "class A {}");
        put(repo, "src/test/java/Broken.java", "not Java and never read");
        List<String> args = command(repo, output); args.addAll(List.of("--source-root", "src/main/java"));
        Main.run(args.toArray(String[]::new));
        JsonNode doc = new ObjectMapper().readTree(Files.readAllBytes(output));
        assertFalse(doc.path("source").has("testRoots")); assertEquals(0, doc.path("nodes").size()); assertEquals(0, doc.path("diagnostics").size());
    }
}
