package io.traqen.javaindex;

import com.fasterxml.jackson.databind.JsonNode;
import com.fasterxml.jackson.databind.ObjectMapper;
import com.networknt.schema.JsonSchemaFactory;
import com.networknt.schema.SpecVersion;
import java.io.IOException;
import java.nio.file.*;
import java.nio.file.attribute.PosixFilePermission;
import java.util.*;
import org.junit.jupiter.api.Test;
import static org.junit.jupiter.api.Assertions.*;

/** Synthetic source/archive inputs only. Project builds, tests and application code are never run. */
class WholeProjectTest {
    private static final ObjectMapper JSON = new ObjectMapper();
    private static final String COMMIT = "e".repeat(40);

    private Path directory() throws IOException {
        Path base = Path.of("target", "tmp").toAbsolutePath();
        Files.createDirectories(base);
        return Files.createTempDirectory(base, "whole-project-");
    }
    private static void put(Path root, String name, String text) throws IOException {
        Path file = root.resolve(name);
        Files.createDirectories(file.getParent());
        Files.writeString(file, text);
    }
    private static Set<String> ids(JsonNode document) {
        Set<String> result = new TreeSet<>();
        document.path("nodes").forEach(node -> result.add(node.path("id").asText()));
        return result;
    }
    private static boolean edge(JsonNode document, String from, String to, String kind) {
        for (JsonNode e : document.path("edges")) if (e.path("from").asText().equals(from)
                && e.path("to").asText().equals(to) && e.path("kind").asText().equals(kind)) return true;
        return false;
    }
    private static String[] command(Path repo, Path output, String... extra) {
        List<String> args = new ArrayList<>(List.of("index", "--repo-root", repo.toString(),
                "--archive-commit", COMMIT, "--out", output.toString()));
        args.addAll(List.of(extra));
        return args.toArray(String[]::new);
    }
    private Path library() throws IOException {
        Path repo = directory();
        put(repo, "core/src/main/java/demo/Worker.java", """
                package demo;
                public class Worker {
                  public String work() { return new Helper().answer(); }
                  private void unused() { new Helper().answer(); }
                }
                """);
        put(repo, "util/src/main/java/demo/Helper.java", "package demo; public class Helper { public String answer() { return \"not executed\"; } }");
        put(repo, "core/src/main/java/demo/UnusedEntity.java", """
                package demo;
                @com.baomidou.mybatisplus.annotation.TableName("unused_entity")
                class UnusedEntity { public long id() { return 1; } }
                """);
        put(repo, "core/src/test/java/demo/LibraryTest.java", """
                package demo;
                class LibraryTest {
                  @org.junit.jupiter.api.Test void smoke() { helper(); }
                  @org.junit.jupiter.api.Test void noProductionCalls() { }
                  void helper() { new Worker().work(); }
                  void unusedHelper() { helper(); }
                }
                """);
        put(repo, "util/src/test/java/demo/OldTest.java", "package demo; class OldTest { @org.junit.Test void old() { new Helper().answer(); } }");
        return repo;
    }

    @Test void noEntrypointMultiModuleArchiveInventoriesEveryMethodTableAndTest() throws Exception {
        Path repo = library(), out = directory().resolve("index.json");
        Main.run(command(repo, out, "--discover-roots", "--all-methods", "--no-config-values"));
        byte[] first = Files.readAllBytes(out);
        JsonNode doc = JSON.readTree(first);
        assertEquals("本地仓库", doc.path("source").path("repo").asText());
        assertEquals(COMMIT, doc.path("source").path("commit").asText());
        assertEquals(List.of("core/src/main/java", "util/src/main/java"), JSON.convertValue(doc.path("source").path("sourceRoots"), List.class));
        assertEquals(List.of("core/src/test/java", "util/src/test/java"), JSON.convertValue(doc.path("source").path("testRoots"), List.class));
        assertTrue(ids(doc).containsAll(Set.of("java:demo.Worker#work()", "java:demo.Worker#unused()", "java:demo.Helper#answer()",
                "java:demo.UnusedEntity#id()", "table:unused_entity", "test:demo.LibraryTest#smoke", "test:demo.LibraryTest#noProductionCalls",
                "test:demo.OldTest#old", "java:demo.LibraryTest#helper()", "java:demo.LibraryTest#unusedHelper()")));
        assertTrue(edge(doc, "java:demo.Worker#work()", "java:demo.Helper#answer()", "calls"));
        assertTrue(edge(doc, "java:demo.Worker#unused()", "java:demo.Helper#answer()", "calls"));
        assertTrue(edge(doc, "java:demo.LibraryTest#smoke()", "java:demo.LibraryTest#helper()", "calls"));
        assertTrue(edge(doc, "java:demo.LibraryTest#helper()", "java:demo.Worker#work()", "calls"));
        assertTrue(edge(doc, "test:demo.LibraryTest#smoke", "java:demo.Worker#work()", "exercises"));
        for (JsonNode n : doc.path("nodes")) assertNotEquals("entrypoint", n.path("kind").asText());
        for (JsonNode e : doc.path("edges")) assertFalse(e.path("kind").asText().equals("accesses"), "An unused table does not imply access");
        assertFalse(Files.exists(repo.resolve(".git")));
        Main.run(command(repo, out, "--all-methods", "--no-config-values", "--discover-roots"));
        assertArrayEquals(first, Files.readAllBytes(out));
        var schema = JsonSchemaFactory.getInstance(SpecVersion.VersionFlag.V202012)
                .getSchema(JSON.readTree(Files.readAllBytes(Path.of("../contract/traqen-index.schema.json"))));
        assertEquals(Set.of(), schema.validate(doc));
    }

    @Test void legacyModeStillDoesNotInventLibraryReachability() throws Exception {
        Path repo = library(), out = directory().resolve("index.json");
        Main.run(command(repo, out, "--scan-root", "core/src/main/java", "--scan-root", "util/src/main/java",
                "--source-root", "core/src/main/java", "--source-root", "util/src/main/java"));
        JsonNode doc = JSON.readTree(Files.readAllBytes(out));
        assertEquals(Set.of(), ids(doc));
        assertEquals(0, doc.path("edges").size());
    }

    @Test void allMethodsCanUseExplicitScanRootsWithoutDiscovery() throws Exception {
        Path repo = directory(), out = directory().resolve("index.json");
        put(repo, "src/main/java/demo/Only.java", "package demo; class Only { void entry() { leaf(); } void leaf() {} }");
        Main.run(command(repo, out, "--scan-root", "src/main/java", "--all-methods"));
        JsonNode doc = JSON.readTree(Files.readAllBytes(out));
        assertTrue(ids(doc).containsAll(Set.of("java:demo.Only#entry()", "java:demo.Only#leaf()")));
        assertTrue(edge(doc, "java:demo.Only#entry()", "java:demo.Only#leaf()", "calls"));
    }

    @Test void discoverySkipsNestedGitWorktreesGeneratedTreesAndSymbolicRoots() throws Exception {
        Path repo = library(), external = directory();
        put(repo, "nested/.git/config", "not inspected");
        put(repo, "nested/src/main/java/Ignore.java", "not valid Java");
        put(repo, "worktree/.git", "gitdir: not-followed");
        put(repo, "worktree/src/main/java/Ignore.java", "not valid Java");
        for (String skipped : List.of("target", "build", "classes", "node_modules", ".git", ".gradle", ".toolchain"))
            put(repo, skipped + "/module/src/main/java/Ignore.java", "not valid Java");
        put(external, "src/main/java/Outside.java", "not valid Java");
        Files.createSymbolicLink(repo.resolve("linked"), external);
        ProjectRoots.Inputs found = ProjectRoots.discover(repo);
        assertEquals(List.of("core/src/main/java", "util/src/main/java"), found.mainRoots());
        assertEquals(List.of("core/src/test/java", "util/src/test/java"), found.testRoots());
    }

    @Test void nestedGitInsideSelectedJavaRootIsRejectedBeforeParsing() throws Exception {
        for (String marker : List.of(".git", ".git/config")) {
            Path repo = directory(), out = directory().resolve("index.json");
            put(repo, "src/main/java/vendor/" + marker, "not inspected");
            put(repo, "src/main/java/vendor/Ignore.java", "not valid Java");
            Files.writeString(out, "previous index");
            var error = assertThrows(IOException.class, () -> Main.run(command(repo, out, "--discover-roots", "--all-methods")));
            assertEquals("Nested Git repository in a Java source root is not supported", error.getMessage());
            assertEquals("previous index", Files.readString(out));
        }
    }

    @Test void selectedRootSymlinkFailurePreservesOutput() throws Exception {
        Path repo = directory(), outside = directory().resolve("Keep.java"), out = directory().resolve("index.json");
        put(repo, "src/main/java/Good.java", "class Good { void method() {} }");
        Files.writeString(outside, "source remains unchanged");
        Files.createSymbolicLink(repo.resolve("src/main/java/Linked.java"), outside);
        Files.writeString(out, "previous index");
        assertThrows(IOException.class, () -> Main.run(command(repo, out, "--discover-roots", "--all-methods")));
        assertEquals("previous index", Files.readString(out));
        assertEquals("source remains unchanged", Files.readString(outside));
    }

    @Test void noConfigValuesSkipsDefaultsAndNeverOpensResourceFiles() throws Exception {
        Path repo = directory(), out = directory().resolve("safe.json"), legacy = directory().resolve("legacy.json");
        put(repo, "src/main/java/demo/Settings.java", """
                package demo;
                class Settings {
                  @org.springframework.beans.factory.annotation.Value("${service.timeout:synthetic-default}") String timeout;
                  String timeout() { return timeout; }
                }
                """);
        // An unreadable/dangling resource must not matter; discovery authorizes Java only.
        Files.createDirectories(repo.resolve("src/main/resources"));
        Files.createSymbolicLink(repo.resolve("src/main/resources/application.yml"), repo.resolve("MUST-NOT-OPEN"));
        Main.run(command(repo, out, "--discover-roots", "--all-methods", "--no-config-values"));
        JsonNode doc = JSON.readTree(Files.readAllBytes(out));
        JsonNode config = null;
        for (JsonNode n : doc.path("nodes")) if (n.path("id").asText().equals("config:service.timeout")) config = n;
        assertNotNull(config);
        assertFalse(config.has("defaultValue"));
        assertEquals(0, config.path("definedIn").size());
        assertFalse(doc.path("source").has("configFiles"));
        assertFalse(Files.readString(out).contains("synthetic-default"));
        Main.run(command(repo, legacy, "--discover-roots", "--all-methods"));
        assertTrue(Files.readString(legacy).contains("synthetic-default"), "Historical default behavior is unchanged");
        assertThrows(IllegalArgumentException.class, () -> Main.run(command(repo, out, "--discover-roots", "--all-methods", "--no-config-values",
                "--config-file", "src/main/resources/application.yml")));
    }

    @Test void noConfigValuesNeverParsesOrHashesLombokConfiguration() throws Exception {
        Path repo = directory();
        put(repo, "src/main/java/demo/A.java", "package demo; class A { void a() {} }");
        Files.write(repo.resolve("lombok.config"), new byte[]{(byte) 0xff, (byte) 0xfe});
        var safe = new LombokConfiguration(repo, true);
        var settings = safe.forSource(repo.resolve("src/main/java/demo/A.java"));
        assertTrue(safe.sources().isEmpty(), "No configuration contents hash is produced");
        assertTrue(settings.problems().stream().allMatch(p -> p.contains("configuration contents omitted")));
        assertFalse(settings.valid("lombok.accessors.chain"));
        var legacy = new LombokConfiguration(repo);
        assertTrue(legacy.forSource(repo.resolve("src/main/java/demo/A.java")).problems().stream().anyMatch(p -> p.contains("invalid UTF-8")));
        assertEquals(1, legacy.sources().size(), "Historical mode retains its existing configuration provenance");
    }

    @Test void readOnlyArchiveSourcesAndMetadataRemainUntouched() throws Exception {
        Path repo = directory(), out = directory().resolve("index.json");
        put(repo, "src/main/java/Library.java", "class Library { void call() { leaf(); } private void leaf() {} }");
        Path source = repo.resolve("src/main/java/Library.java");
        byte[] bytes = Files.readAllBytes(source);
        var mtime = Files.getLastModifiedTime(source);
        boolean posix = Files.getFileStore(source).supportsFileAttributeView("posix");
        Set<PosixFilePermission> original = posix ? Files.getPosixFilePermissions(source) : Set.of();
        boolean originalReadOnly = !posix && (boolean) Files.getAttribute(source, "dos:readonly");
        if (posix) Files.setPosixFilePermissions(source, Set.of(PosixFilePermission.OWNER_READ));
        else Files.setAttribute(source, "dos:readonly", true);
        try {
            Main.run(command(repo, out, "--discover-roots", "--all-methods", "--no-config-values"));
            assertArrayEquals(bytes, Files.readAllBytes(source));
            assertEquals(mtime, Files.getLastModifiedTime(source));
            if (posix) assertEquals(Set.of(PosixFilePermission.OWNER_READ), Files.getPosixFilePermissions(source));
            else assertEquals(Boolean.TRUE, Files.getAttribute(source, "dos:readonly"));
            assertFalse(Files.exists(repo.resolve(".git")));
        } finally {
            if (posix) Files.setPosixFilePermissions(source, original);
            else Files.setAttribute(source, "dos:readonly", originalReadOnly);
        }
    }

    @Test void modeFlagsAreExplicitUniqueAndRejectUnsupportedSha256() throws Exception {
        Path repo = directory(), out = directory().resolve("index.json");
        put(repo, "src/main/java/A.java", "class A { void a() {} }");
        for (String flag : List.of("--all-methods", "--discover-roots", "--no-config-values"))
            assertThrows(IllegalArgumentException.class, () -> Main.run(command(repo, out, flag, flag)));
        assertThrows(IllegalArgumentException.class, () -> Main.run(new String[]{"index", "--repo-root", repo.toString(), "--out", out.toString(),
                "--archive-commit", "a".repeat(64), "--discover-roots", "--all-methods"}));
        assertFalse(Files.exists(out));
    }
}
