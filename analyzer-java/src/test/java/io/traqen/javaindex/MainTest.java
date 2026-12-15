package io.traqen.javaindex;

import org.junit.jupiter.api.Test;
import java.io.IOException;
import java.nio.charset.StandardCharsets;
import java.nio.file.*;
import java.util.*;
import static org.junit.jupiter.api.Assertions.*;

/** CLI failures never write a partial index or touch source. No corpus code is executed. */
class MainTest {
    private Path directory() throws IOException {
        Path base = Path.of("target", "tmp").toAbsolutePath();
        Files.createDirectories(base);
        return Files.createTempDirectory(base, "cli-");
    }
    private String[] args(Path repo, Path out) {
        return new String[]{"index", "--repo-root", repo.toString(), "--scan-root", "src/main/java", "--out", out.toString()};
    }
    @Test void workspaceAliasAllowsNewOutput() throws Exception {
        boolean windows = java.io.File.separatorChar == '\\';
        Path raw = windows ? Files.createTempDirectory(Path.of(System.getenv("TEMP")), "T103-") : directory();
        Path real = raw.toRealPath();
        Path alias = windows ? Path.of(raw.toString().toLowerCase(Locale.ROOT))
                : Files.createSymbolicLink(directory().resolve("alias"), real);
        Path output = (windows ? alias : real).resolve("new/index.json");
        assertEquals(real.resolve("new/index.json"), Main.validateOutput(real.resolve("repo"), alias.toRealPath(), output, List.of(), null));
        assertFalse(Files.exists(output.getParent()));
        if (windows) Files.delete(raw);
    }

    @Test void rejectsOutsideAndInternalLinkWithSafeReason() throws Exception {
        Path workspace = directory().toRealPath(), repo = Files.createDirectory(workspace.resolve("repo"));
        Path link = Files.createSymbolicLink(workspace.resolve("link"), Files.createDirectory(workspace.resolve("internal")));
        Path input = Files.writeString(workspace.resolve("input"), "keep");
        var cases = Map.of(directory().resolve("out"), "OUTSIDE", link.resolve("out"), "LINK",
                workspace.resolve("corpus/out"), "CORPUS", repo.resolve("out"), "SOURCE",
                workspace.resolve("Keep.JAVA"), "SOURCE", input, "INPUT");
        for (var item : cases.entrySet()) {
            IOException failure = assertThrows(IOException.class,
                    () -> Main.validateOutput(repo, workspace, item.getKey(), List.of(input), input));
            var bytes = new java.io.ByteArrayOutputStream();
            Main.printSafeFailure(failure, new java.io.PrintStream(bytes));
            assertEquals("java.io.IOException: TRAQEN_PATH_" + item.getValue(), bytes.toString().lines().findFirst().orElseThrow());
            assertFalse(bytes.toString().contains(workspace.toString()));
        }
    }

    @Test void rejectsInvalidAndDuplicateArguments() {
        assertThrows(IllegalArgumentException.class, () -> Main.run(new String[0]));
        assertThrows(IllegalArgumentException.class, () -> Main.run(new String[]{"wrong"}));
        assertThrows(IllegalArgumentException.class, () -> Main.run(new String[]{"index", "--bad", "x"}));
        assertThrows(IllegalArgumentException.class, () -> Main.run(new String[]{"index", "--out", "a", "--out", "b"}));
        assertThrows(IllegalArgumentException.class, () -> Main.run(new String[]{"index", "--repo-root"}));
    }
    @Test void rejectsOutputInsideRepositoryBeforeWriting() throws Exception {
        Path repo = directory(), out = repo.resolve("source.txt");
        Files.writeString(out, "original", StandardCharsets.UTF_8);
        assertThrows(IOException.class, () -> Main.run(args(repo, out)));
        assertEquals("original", Files.readString(out));
    }
    @Test void rejectsOutputOutsideWorkspaceBeforeCreatingDirectories() throws Exception {
        Path repo = directory();
        Path outside = Path.of(System.getProperty("user.dir")).getParent().getParent().resolve("T1-MUST-NOT-WRITE/index.json");
        assertFalse(Files.exists(outside.getParent()));
        assertThrows(IOException.class, () -> Main.run(args(repo, outside)));
        assertFalse(Files.exists(outside.getParent()));
    }
    @Test void rejectsOutputJavaFiles() throws Exception {
        Path repo = directory(), out = directory().resolve("Keep.java");
        Files.writeString(out, "original");
        assertThrows(IOException.class, () -> Main.run(args(repo, out)));
        assertEquals("original", Files.readString(out));
    }
    @Test void rejectsOutputDirectorySymlinkIntoRepository() throws Exception {
        Path repo = directory(), other = directory(), out = repo.resolve("keep.txt");
        Files.writeString(out, "original");
        Path alias = other.resolve("alias");
        Files.createSymbolicLink(alias, repo);
        assertThrows(IOException.class, () -> Main.run(args(repo, alias.resolve("keep.txt"))));
        assertEquals("original", Files.readString(out));
    }
    @Test void gitFailurePreservesExistingOutput() throws Exception {
        Path repo = directory(), out = directory().resolve("index.json");
        Files.writeString(out, "original");
        assertThrows(IOException.class, () -> Main.run(args(repo, out)));
        assertEquals("original", Files.readString(out));
    }
    @Test void missingOriginUsesTruthfulLocalLabelWithoutInventingMetadata() throws Exception {
        Path repo = directory(), out = directory().resolve("index.json");
        Path src = repo.resolve("src/main/java/A.java");
        Files.createDirectories(src.getParent());
        Files.writeString(src, "class A {}\n");
        git(repo, "init", "--initial-branch=main");
        git(repo, "add", "src/main/java/A.java");
        git(repo, "-c", "user.name=Traqen Test", "-c", "user.email=test@example.invalid", "-c", "commit.gpgsign=false", "commit", "-m", "synthetic fixture");
        Main.run(args(repo, out));
        var document = new com.fasterxml.jackson.databind.ObjectMapper().readTree(Files.readAllBytes(out));
        assertEquals("本地仓库", document.path("source").path("repo").asText());
        assertTrue(document.path("source").path("commit").asText().matches("[0-9a-f]{40}"));
        byte[] first = Files.readAllBytes(out);
        Main.run(args(repo, out));
        assertArrayEquals(first, Files.readAllBytes(out));
    }
    @Test void sourceScannerRejectsEscapesGeneratedAndSymbolicPaths() throws Exception {
        Path repo = directory();
        Path source = repo.resolve("src/main/java");
        Files.createDirectories(source);
        for (String invalid : List.of("../src/main/java", "/src/main/java", "target/src/main/java", "src/test/java", "src/main/java/missing"))
            assertThrows(IOException.class, () -> JavaHttpAnalyzer.analyze(repo, List.of(invalid), "fixture", "a".repeat(40)), invalid);
        Path alias = source.resolve("Linked.java");
        Path outside = directory().resolve("NotRead.java");
        Files.writeString(outside, "this is deliberately not valid Java");
        Files.createSymbolicLink(alias, outside);
        assertThrows(IOException.class, () -> JavaHttpAnalyzer.analyze(repo, List.of("src/main/java"), "fixture", "a".repeat(40)));
    }
    @Test void neverOverwritesRulesInput() throws Exception {
        Path repo = directory(), rule = directory().resolve("rules.json");
        Files.writeString(rule, "{\"rules\":[]}");
        var error = assertThrows(IOException.class, () -> Main.run(new String[]{"index", "--repo-root", repo.toString(),
                "--scan-root", "src/main/java", "--rules", rule.toString(), "--out", rule.toString()}));
        assertEquals("Output must not overwrite the rules input", error.getMessage());
        assertEquals("{\"rules\":[]}", Files.readString(rule));
    }
    @Test void classpathAndMetricsRequireSourceRoots() throws Exception {
        Path repo = directory(), output = directory().resolve("out.json");
        for (String option : List.of("--classpath-file", "--metrics-out"))
            assertThrows(IllegalArgumentException.class, () -> Main.run(new String[]{"index", "--repo-root", repo.toString(),
                    "--scan-root", "src/main/java", option, output.toString(), "--out", output.toString()}));
        assertFalse(Files.exists(output));
    }
    @Test void metricsCannotOverwriteInputsOrIndex() throws Exception {
        Path repo = directory(), output = directory().resolve("out.json"), input = directory().resolve("cp.txt");
        Files.writeString(input, "original");
        for (Path metrics : List.of(input, output)) {
            assertThrows(IOException.class, () -> Main.run(new String[]{"index", "--repo-root", repo.toString(),
                    "--scan-root", "src/main/java", "--source-root", "src/main/java", "--classpath-file", input.toString(),
                    "--metrics-out", metrics.toString(), "--out", output.toString()}));
        }
        assertEquals("original", Files.readString(input)); assertFalse(Files.exists(output));
    }
    @Test void archiveProvenanceWorksWithoutGitAndIsDeterministic() throws Exception {
        Path repo = directory(), out = directory().resolve("archive.json");
        Path source = repo.resolve("src/main/java/A.java");
        Files.createDirectories(source.getParent()); Files.writeString(source, "class A {}\n");
        List<String> command = new ArrayList<>(List.of(args(repo, out)));
        command.addAll(List.of("--archive-commit", "b".repeat(40), "--archive-origin", "https://example.invalid/archive.git"));
        Main.run(command.toArray(String[]::new));
        byte[] first = Files.readAllBytes(out);
        var document = new com.fasterxml.jackson.databind.ObjectMapper().readTree(first);
        assertEquals("b".repeat(40), document.path("source").path("commit").asText());
        assertEquals("https://example.invalid/archive.git", document.path("source").path("repo").asText());
        assertFalse(Files.exists(repo.resolve(".git")));
        Main.run(command.toArray(String[]::new)); assertArrayEquals(first, Files.readAllBytes(out));
    }
    @Test void archiveRequiresValidCommitAndCannotOverrideGit() throws Exception {
        Path repo = directory(), out = directory().resolve("archive.json");
        for (List<String> extra : List.of(List.of("--archive-origin", "fixture"), List.of("--archive-commit", "short", "--archive-origin", "fixture"),
                List.of("--archive-commit", "b".repeat(40), "--archive-origin", " "))) {
            List<String> command = new ArrayList<>(List.of(args(repo, out))); command.addAll(extra);
            assertThrows(IllegalArgumentException.class, () -> Main.run(command.toArray(String[]::new)));
        }
        Files.createDirectory(repo.resolve(".git"));
        List<String> command = new ArrayList<>(List.of(args(repo, out)));
        command.addAll(List.of("--archive-commit", "b".repeat(40), "--archive-origin", "fixture"));
        assertThrows(IOException.class, () -> Main.run(command.toArray(String[]::new)));
        assertFalse(Files.exists(out));
    }
    @Test void archiveModeCannotWriteIntoCorpusWithAnotherRepo() throws Exception {
        Path repo = directory();
        Path out = Path.of(System.getProperty("traqen.workspace", System.getProperty("user.dir"))).resolve("corpus/T7-MUST-NOT-WRITE.json");
        assertFalse(Files.exists(out));
        var failure = assertThrows(IOException.class, () -> Main.run(args(repo, out)));
        assertEquals("Output must not write into the read-only corpus", failure.getMessage());
        assertFalse(Files.exists(out));
    }
    @Test void jobRulesRequireSourceRootsAndPreserveOutput() throws Exception {
        Path repo = directory(), out = directory().resolve("index.json"), rules = directory().resolve("rules.json");
        Path source = repo.resolve("src/main/java/demo/Handler.java");
        Files.createDirectories(source.getParent());
        Files.writeString(source, "package demo; interface Handler { String execute(String value); }\n");
        Files.writeString(rules, """
                {"rules":[],"jobRules":[{"id":"job","description":"Synthetic source contract",
                "handlerInterface":"demo.Handler","entryMethod":"execute","paramTypes":["java.lang.String"],
                "componentAnnotation":"org.springframework.stereotype.Component","beanNameRule":"lowercase_first_character",
                "basis":[{"file":"src/main/java/demo/Handler.java","startLine":1,"endLine":1,"snippet":"interface Handler"}]}]}
                """);
        git(repo, "init", "--initial-branch=main");
        git(repo, "add", "src/main/java/demo/Handler.java");
        git(repo, "-c", "user.name=Traqen Test", "-c", "user.email=test@example.invalid", "-c", "commit.gpgsign=false", "commit", "-m", "synthetic fixture");
        git(repo, "remote", "add", "origin", "https://example.invalid/job.git");
        Files.writeString(out, "original");
        var error = assertThrows(IllegalArgumentException.class, () -> Main.run(new String[]{"index", "--repo-root", repo.toString(),
                "--scan-root", "src/main/java", "--rules", rules.toString(), "--out", out.toString()}));
        assertEquals("Job entrypoint rules require --source-root for interface and method proof", error.getMessage());
        assertEquals("original", Files.readString(out));
    }
    private static void git(Path repo, String... command) throws Exception {
        List<String> args = new ArrayList<>(List.of("git", "-C", repo.toString(), "-c", "core.hooksPath=/dev/null", "-c", "init.templateDir=", "-c", "core.fsmonitor=false"));
        args.addAll(List.of(command));
        ProcessBuilder builder = new ProcessBuilder(args).redirectErrorStream(true);
        builder.environment().keySet().removeIf(k -> k.startsWith("GIT_"));
        builder.environment().put("GIT_CONFIG_GLOBAL", "/dev/null");
        builder.environment().put("GIT_CONFIG_SYSTEM", "/dev/null");
        Process process = builder.start();
        String text = new String(process.getInputStream().readAllBytes(), StandardCharsets.UTF_8);
        assertEquals(0, process.waitFor(), text);
    }
}
