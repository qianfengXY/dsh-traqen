package io.traqen.javaindex;

import com.fasterxml.jackson.databind.JsonNode;
import com.fasterxml.jackson.databind.ObjectMapper;
import java.io.IOException;
import java.nio.charset.StandardCharsets;
import java.nio.file.*;
import java.util.*;
import org.junit.jupiter.api.Test;
import static org.junit.jupiter.api.Assertions.*;

/** Synthetic workspace fixtures only: neither Git nor the read-only corpus is needed. */
class SourceFingerprintsTest {
    private static final ObjectMapper JSON = new ObjectMapper();
    private static final String FILE = "module/src/main/java/demo/Outer.java";
    private record Fixture(Path repo, Path files, Path output) { }

    private Path directory() throws IOException {
        Path base = Path.of("target", "tmp").toAbsolutePath();
        Files.createDirectories(base);
        return Files.createTempDirectory(base, "fingerprints-");
    }
    private Fixture fixture() throws IOException {
        Path base = directory(), repo = base.resolve("archive");
        Files.createDirectories(repo);
        return new Fixture(repo, base.resolve("files.json"), base.resolve("output/fingerprints.json"));
    }
    private void source(Fixture f, String name, String text) throws IOException {
        Path file = f.repo.resolve(name);
        Files.createDirectories(file.getParent());
        Files.writeString(file, text, StandardCharsets.UTF_8);
    }
    private void files(Fixture f, String... names) throws IOException { Files.write(f.files, JSON.writeValueAsBytes(names)); }
    private String[] args(Fixture f) {
        return new String[]{"fingerprints", "--repo-root", f.repo.toString(), "--files-file", f.files.toString(), "--out", f.output.toString()};
    }
    private JsonNode run(Fixture f) throws IOException {
        Main.run(args(f));
        return JSON.readTree(Files.readAllBytes(f.output));
    }
    private JsonNode method(JsonNode document, String owner, String name) {
        for (JsonNode file : document.path("files")) for (JsonNode m : file.path("methods"))
            if (m.path("className").asText().equals(owner) && m.path("methodName").asText().equals(name)) return m;
        fail("Missing method: " + owner + "#" + name); return null;
    }
    private JsonNode type(JsonNode document, String name) {
        for (JsonNode file : document.path("files")) for (JsonNode t : file.path("types"))
            if (t.path("className").asText().equals(name)) return t;
        fail("Missing type: " + name); return null;
    }
    private String hash(JsonNode item) {
        String value = item.path("sha256").asText();
        assertTrue(value.matches("[0-9a-f]{64}"), value);
        return value;
    }
    private Set<String> keys(JsonNode node) {
        Set<String> result = new TreeSet<>(); node.fieldNames().forEachRemaining(result::add); return result;
    }

    @Test void dispatchWorksWithoutGitAndMatchesExactIndexerEvidence() throws Exception {
        Fixture f = fixture(); files(f, FILE);
        source(f, FILE, """
                package demo;
                import org.springframework.web.bind.annotation.*;
                /** Not part of the method range. */
                @RestController
                class Outer {
                    /** Attached Javadoc before the annotation. */
                    @GetMapping("/x")
                    public String first(
                            final String input
                    ) {
                        return input;
                    }
                }
                """);
        assertFalse(Files.exists(f.repo.resolve(".git")));
        JsonNode result = run(f), method = method(result, "demo.Outer", "first");
        assertEquals(Set.of("files"), keys(result));
        assertEquals(Set.of("file", "methods", "types"), keys(result.path("files").get(0)));
        assertEquals(Set.of("className", "methodName", "startLine", "endLine", "parameterTypes", "sha256"), keys(method));
        assertEquals(JSON.valueToTree(List.of("String")), method.path("parameterTypes"));
        assertEquals(Set.of("className", "startLine", "endLine", "sha256"), keys(type(result, "demo.Outer")));
        assertEquals(FILE, result.path("files").get(0).path("file").asText());
        assertEquals(7, method.path("startLine").asInt()); assertEquals(12, method.path("endLine").asInt());
        Map<String, Object> index = JavaHttpAnalyzer.analyze(f.repo, List.of("module/src/main/java"), "synthetic", "a".repeat(40));
        JsonNode nodes = JSON.valueToTree(index.get("nodes"));
        JsonNode symbol = null;
        for (JsonNode node : nodes) if (node.path("symbolKind").asText().equals("method")) symbol = node;
        assertNotNull(symbol);
        assertEquals(result.path("files").get(0).path("file"), symbol.path("evidence").path("file"));
        assertEquals(method.path("startLine"), symbol.path("evidence").path("startLine"));
        assertEquals(method.path("endLine"), symbol.path("evidence").path("endLine"));
        assertEquals(method.path("parameterTypes"), symbol.path("paramTypes"));
        hash(method);
    }

    @Test void ignoresWhitespaceNewlinesAndAllAttachedOrOrphanComments() throws Exception {
        Fixture f = fixture(); files(f, FILE);
        source(f, FILE, """
                package demo;
                @Deprecated class Outer {
                    int field = 1;
                    @Deprecated int first(final int n) {
                        String marker = "/* literal */ // not a comment";
                        class Local { int hidden() { return 1; } }
                        Runnable job = new Runnable() { public void run() { work(); } };
                        return n + field;
                    }
                    @Deprecated static class Inner { int second() { return 7; } }
                }
                """);
        JsonNode baseline = run(f);
        String changed = """
                // before package
                package demo;
                /** attached type documentation */
                @Deprecated
                class Outer{
                // attached field comment
                int field=1; /* after field */
                /** attached method documentation */
                @Deprecated
                int first(
                    final int n // parameter comment
                ){
                    // attached statement comment
                    String marker="/* literal */ // not a comment";
                    class Local{/* orphan local comment */ int hidden(){return 1;}}
                    Runnable job=new Runnable(){public void run(){/* body */work();}};
                    return n /* operator comment */ +field;
                    // orphan trailing method comment
                }
                /** nested type comment */
                @Deprecated static class Inner{
                    // attached nested method comment
                    int second(){return 7; /* trailing statement */}
                    // orphan nested class comment
                }
                // orphan outer class comment
                }
                // orphan compilation unit comment
                """;
        source(f, FILE, changed.replace("\n", "\r\n"));
        JsonNode edited = run(f);
        for (String owner : List.of("demo.Outer", "demo.Outer.Inner")) assertEquals(hash(type(baseline, owner)), hash(type(edited, owner)));
        assertEquals(hash(method(baseline, "demo.Outer", "first")), hash(method(edited, "demo.Outer", "first")));
        assertEquals(hash(method(baseline, "demo.Outer.Inner", "second")), hash(method(edited, "demo.Outer.Inner", "second")));
        assertNotEquals(method(baseline, "demo.Outer", "first").path("startLine"), method(edited, "demo.Outer", "first").path("startLine"));
    }

    @Test void codeSignatureAnnotationsAndLiteralTokensChangeMethodHash() throws Exception {
        Fixture f = fixture(); files(f, FILE);
        String baseline = "package demo; class Outer { int first(int n) { String s = \"a b\"; return n + 1; } }\n";
        source(f, FILE, baseline);
        String expected = hash(method(run(f), "demo.Outer", "first"));
        for (String changed : List.of(baseline.replace("int first", "long first"),
                baseline.replace("int n", "final int n"), baseline.replace("int n", "long n"),
                baseline.replace("int first", "@Deprecated int first"), baseline.replace(") { String", ") throws Exception { String"),
                baseline.replace("n + 1", "n - 1"), baseline.replace("+ 1", "+ 2"), baseline.replace("+ 1", "+ 0x1"),
                baseline.replace("a b", "a  b"), baseline.replace("a b", "a\\nb"))) {
            source(f, FILE, changed);
            assertNotEquals(expected, hash(method(run(f), "demo.Outer", "first")), changed);
        }
    }

    @Test void stringCharEscapesAndTextBlockContentsAreNotRemovedAsComments() throws Exception {
        Fixture f = fixture(); files(f, FILE);
        String baseline = "class Outer { String first() { char c = ' '; return \"// literal /* data */\"; } }\n";
        source(f, FILE, baseline);
        String expected = hash(method(run(f), "Outer", "first"));
        for (String changed : List.of(baseline.replace("' '", "'\\t'"), baseline.replace("data", "DATA"), baseline.replace("// literal", "//  literal"))) {
            source(f, FILE, changed); assertNotEquals(expected, hash(method(run(f), "Outer", "first")));
        }
        String textBlock = "class Outer { String first() { return \"\"\"\n    // text, not a comment\n    hello world\n    \"\"\"; } }\n";
        source(f, FILE, textBlock);
        String textHash = hash(method(run(f), "Outer", "first"));
        source(f, FILE, textBlock.replace("\n", "\r\n"));
        assertEquals(textHash, hash(method(run(f), "Outer", "first")));
        source(f, FILE, textBlock.replace("hello world", "hello  world"));
        assertNotEquals(textHash, hash(method(run(f), "Outer", "first")));
    }

    @Test void classHashIncludesFieldsInitializersAnnotationsAndNestedCode() throws Exception {
        Fixture f = fixture(); files(f, FILE);
        String baseline = "@Deprecated class Outer { int field=1; { field++; } int first(){return 0;} static class Inner { int n=3; } }\n";
        source(f, FILE, baseline); JsonNode document = run(f);
        String typeHash = hash(type(document, "Outer")), methodHash = hash(method(document, "Outer", "first"));
        for (String changed : List.of(baseline.replace("field=1", "field=2"), baseline.replace("field++", "field--"),
                baseline.replace("@Deprecated", "@SuppressWarnings(\"x\")"), baseline.replace("n=3", "n=4"))) {
            source(f, FILE, changed); JsonNode result = run(f);
            assertNotEquals(typeHash, hash(type(result, "Outer")), changed);
            assertEquals(methodHash, hash(method(result, "Outer", "first")), changed);
        }
    }

    @Test void nestedTypeRangesContainAnnotationsAndAnonymousMethodsHaveSeparateIdentities() throws Exception {
        Fixture f = fixture(); files(f, FILE);
        source(f, FILE, """
                package demo;
                @TableName("outer")
                class Outer {
                    int first() {
                        class Local { int hidden() { return 0; } }
                        Object value = new Object() { int anonymous() { return 1; } };
                        return 2;
                    }
                    @TableName("inner")
                    static class Inner {
                        int second() { return 3; }
                    }
                }
                """);
        JsonNode result = run(f), file = result.path("files").get(0);
        assertEquals(2, file.path("types").size()); assertEquals(3, file.path("methods").size());
        assertEquals(1, file.path("methods").findValuesAsText("className").stream().filter(n -> n.contains("$anonymous$")).count());
        assertFalse(file.path("methods").findValuesAsText("methodName").contains("hidden"));
        assertEquals(2, type(result, "demo.Outer").path("startLine").asInt());
        assertEquals(13, type(result, "demo.Outer").path("endLine").asInt());
        JsonNode narrowest = null;
        for (JsonNode t : file.path("types")) if (t.path("startLine").asInt() <= 9 && t.path("endLine").asInt() >= 9
                && (narrowest == null || t.path("endLine").asInt() - t.path("startLine").asInt()
                < narrowest.path("endLine").asInt() - narrowest.path("startLine").asInt())) narrowest = t;
        assertNotNull(narrowest); assertEquals("demo.Outer.Inner", narrowest.path("className").asText());
        assertEquals(9, narrowest.path("startLine").asInt()); assertEquals(12, narrowest.path("endLine").asInt());
        method(result, "demo.Outer.Inner", "second");
    }

    @Test void anonymousFingerprintIdentitiesMatchIndexerIncludingNestedAndOverloadedDeclarations() throws Exception {
        Fixture f = fixture(); files(f, FILE);
        String source = """
                package demo;
                import java.util.List;
                import org.springframework.web.bind.annotation.*;
                @RestController class Outer {
                    @GetMapping("/x") void first() { first(1); first("x"); }
                    void first(int n) { new Runnable() { public void run() { new Runnable() { public void run() {} }; } }; }
                    void first(String... names) { new Runnable() { public void run() {} }; }
                }
                """;
        source(f, FILE, source);
        JsonNode fingerprints = run(f);
        var http = JavaHttpAnalyzer.analyze(f.repo, List.of("module/src/main/java"), "synthetic", "a".repeat(40));
        var graph = CallChainAnalyzer.analyze(f.repo, List.of("module/src/main/java"), List.of(), http).document();
        JsonNode nodes = JSON.valueToTree(graph.get("nodes"));
        int anonymous = 0;
        for (JsonNode node : nodes) if (node.path("className").asText().contains("$anonymous$")) {
            anonymous++;
            JsonNode declaration = method(fingerprints, node.path("className").asText(), node.path("methodName").asText());
            assertEquals(node.path("evidence").path("startLine"), declaration.path("startLine"));
            assertEquals(node.path("evidence").path("endLine"), declaration.path("endLine"));
            hash(declaration);
        }
        assertEquals(3, anonymous);
        source(f, FILE, "\n\n" + source.replace("public void run() {}", "public void run() { /* ignored */ }"));
        JsonNode moved = run(f);
        assertEquals(fingerprints.path("files").get(0).path("methods").findValuesAsText("className"),
                moved.path("files").get(0).path("methods").findValuesAsText("className"));
        assertEquals(fingerprints.path("files").get(0).path("methods").findValuesAsText("sha256"),
                moved.path("files").get(0).path("methods").findValuesAsText("sha256"));
    }

    @Test void anonymousFieldInitializersDoNotAcquireAnOuterMethodIdentity() throws Exception {
        Fixture f = fixture(); files(f, FILE);
        source(f, FILE, "class Outer { void first() { new Object() { Object field = new Object() { void hidden() {} }; void callback() {} }; } }");
        JsonNode methods = run(f).path("files").get(0).path("methods");
        assertEquals(List.of("callback", "first"), methods.findValuesAsText("methodName").stream().sorted().toList());
    }

    @Test void anonymousConstructorArgumentsHaveTheContainingMethodIdentity() throws Exception {
        Fixture f = fixture(); files(f, FILE);
        source(f, FILE, "class Outer { void first() { new Wrapper(new Runnable() { public void run() {} }) { void callback() {} }; } } class Wrapper { Wrapper(Object value) {} }");
        JsonNode methods = run(f).path("files").get(0).path("methods");
        assertEquals(List.of("callback", "first", "run"), methods.findValuesAsText("methodName").stream().sorted().toList());
        for (JsonNode method : methods) if (!method.path("methodName").asText().equals("first")) {
            String owner = method.path("className").asText();
            assertTrue(owner.startsWith("Outer$anonymous$first$"), owner);
            assertEquals(owner.indexOf("$anonymous$"), owner.lastIndexOf("$anonymous$"));
        }
    }

    @Test void handlesInterfacesRecordsEnumsAndDefaultPackageWithoutAnonymousEnumMethods() throws Exception {
        Fixture f = fixture(); files(f, FILE);
        source(f, FILE, """
                interface Api { void request(); }
                record Value(int n) { int first() { return n; } }
                enum Mode { A { int secret() { return 0; } }; int first() { return 1; } }
                @interface Marker { String value(); }
                """);
        JsonNode file = run(f).path("files").get(0);
        assertEquals(4, file.path("types").size()); assertEquals(3, file.path("methods").size());
        assertEquals(List.of("Api", "Marker", "Mode", "Value"), file.path("types").findValuesAsText("className"));
        assertEquals(List.of("Api", "Mode", "Value"), file.path("methods").findValuesAsText("className"));
    }

    @Test void fileAndDeclarationOrderingAndLfOutputAreByteDeterministic() throws Exception {
        Fixture f = fixture();
        String other = "src/main/java/A.java";
        source(f, FILE, "package demo; class Z { void z() {} void a(int n) {} void a() {} } class A { void b() {} }\n");
        source(f, other, "class A {}\n"); files(f, other, FILE);
        JsonNode result = run(f); byte[] first = Files.readAllBytes(f.output);
        files(f, FILE, other); run(f);
        assertArrayEquals(first, Files.readAllBytes(f.output));
        String text = new String(first, StandardCharsets.UTF_8);
        assertFalse(text.contains("\r")); assertTrue(text.endsWith("\n")); assertFalse(text.endsWith("\n\n"));
        assertEquals(List.of(FILE, other), result.path("files").findValuesAsText("file"));
        assertEquals(List.of("b", "a", "a", "z"), result.path("files").get(0).path("methods").findValuesAsText("methodName"));
        try (var entries = Files.list(f.output.getParent())) { assertEquals(List.of(f.output), entries.toList()); }
    }

    @Test void emptyFileListIsValidAndDoesNotEnumerateOrRequireGit() throws Exception {
        Fixture f = fixture(); files(f);
        source(f, FILE, "deliberately invalid and not requested");
        assertEquals(0, run(f).path("files").size());
    }

    @Test void rejectsMalformedJsonNonStringsDuplicatesAndTrailingJson() throws Exception {
        Fixture f = fixture(); source(f, FILE, "class Outer {}\n");
        for (String input : List.of("", "{", "{}", "null", "[1]", "[null]", "[{}]", "[] []", "[\"" + FILE + "\",\"" + FILE + "\"]")) {
            Files.writeString(f.files, input);
            assertThrows(IOException.class, () -> run(f), input);
            assertFalse(Files.exists(f.output.getParent()));
        }
    }

    @Test void rejectsMismatchedMissingTraversalAbsoluteAndGeneratedPaths() throws Exception {
        Fixture f = fixture(); source(f, FILE, "class Outer {}\n");
        for (String invalid : List.of("", "../src/main/java/X.java", "/src/main/java/X.java", "C:/src/main/java/X.java",
                "src\\main\\java\\X.java", "src/test/java/X.java", "src/main/java/X.txt", "src/main/java/missing.java",
                "target/src/main/java/X.java", ".git/src/main/java/X.java", "module/../module/src/main/java/demo/Outer.java",
                "module/./src/main/java/demo/Outer.java", "module//src/main/java/demo/Outer.java", "src/main/java/../X.java")) {
            files(f, invalid); assertThrows(IOException.class, () -> run(f), invalid);
            assertFalse(Files.exists(f.output.getParent()));
        }
    }

    @Test void rejectsSourceAndFilesInputSymbolicLinksWithoutReadingThem() throws Exception {
        Fixture f = fixture(); Path outside = directory().resolve("Bad.java");
        Files.writeString(outside, "not parseable Java");
        Path linked = f.repo.resolve(FILE); Files.createDirectories(linked.getParent()); Files.createSymbolicLink(linked, outside);
        files(f, FILE);
        assertTrue(assertThrows(IOException.class, () -> run(f)).getMessage().contains("symbolic links"));
        Fixture g = fixture(); files(g, "src/main/java/demo/Outer.java");
        Path sourceRoot = g.repo.resolve("src/main/java"); Files.createDirectories(sourceRoot.getParent());
        Files.createSymbolicLink(sourceRoot, linked.getParent().getParent());
        assertTrue(assertThrows(IOException.class, () -> run(g)).getMessage().contains("symbolic links"));
        Fixture h = fixture(); Path realList = directory().resolve("files.json"); Files.writeString(realList, "[]");
        Files.createSymbolicLink(h.files, realList);
        assertTrue(assertThrows(IOException.class, () -> run(h)).getMessage().contains("symbolic links"));
        assertFalse(Files.exists(f.output)); assertFalse(Files.exists(g.output)); assertFalse(Files.exists(h.output));
    }

    @Test void rejectsRepositorySourceInputAndHardLinkOutputAliases() throws Exception {
        Fixture f = fixture(); source(f, FILE, "class Outer {}\n"); files(f, FILE);
        Path source = f.repo.resolve(FILE), alias = directory().resolve("alias.json");
        Files.createLink(alias, source);
        for (Path output : List.of(f.repo.resolve("fingerprints.json"), source, f.files, alias, directory().resolve("Keep.java"))) {
            String[] args = args(f); args[args.length - 1] = output.toString();
            assertThrows(IOException.class, () -> Main.run(args), output.toString());
        }
        Path listAlias = directory().resolve("list-alias.json"); Files.createLink(listAlias, f.files);
        String[] args = args(f); args[args.length - 1] = listAlias.toString();
        assertThrows(IOException.class, () -> Main.run(args));
        assertEquals("class Outer {}\n", Files.readString(source));
        assertArrayEquals(JSON.writeValueAsBytes(new String[]{FILE}), Files.readAllBytes(f.files));
    }

    @Test void rejectsOutputOutsideWorkspaceDirectoriesAndSymbolicParentsBeforeWriting() throws Exception {
        Fixture f = fixture(); files(f); Path workspace = Path.of(System.getProperty("traqen.workspace", System.getProperty("user.dir"))).toRealPath();
        Path outside = workspace.getParent().resolve("fingerprints-must-not-write-" + UUID.randomUUID()).resolve("result.json");
        Path directory = directory(); Path alias = directory.resolve("alias"); Files.createSymbolicLink(alias, f.repo);
        Path fileAlias = directory.resolve("file-alias.json"); Files.createSymbolicLink(fileAlias, f.files);
        for (Path output : List.of(outside, directory, alias.resolve("new/result.json"), fileAlias)) {
            String[] args = args(f); args[args.length - 1] = output.toString();
            assertThrows(IOException.class, () -> Main.run(args), output.toString());
        }
        assertFalse(Files.exists(outside.getParent())); assertFalse(Files.exists(f.repo.resolve("new")));
        assertEquals("[]", Files.readString(f.files));
    }

    @Test void rejectsCorpusOutputEvenWhenTheSelectedRepositoryIsSynthetic() throws Exception {
        Fixture f = fixture(); files(f);
        Path workspace = Path.of(System.getProperty("traqen.workspace", System.getProperty("user.dir"))).toRealPath();
        Path output = workspace.resolve("corpus").resolve("fingerprints-must-not-write-" + UUID.randomUUID()).resolve("out.json");
        String[] args = args(f); args[args.length - 1] = output.toString();
        IOException error = assertThrows(IOException.class, () -> Main.run(args));
        assertTrue(error.getMessage().contains("read-only corpus"), error.getMessage());
        assertFalse(Files.exists(output.getParent())); assertFalse(Files.exists(f.output.getParent()));
    }

    @Test void rejectsRepositoryAndFilesInputOutsideWorkspaceBeforeReading() throws Exception {
        Fixture f = fixture(); files(f);
        Path workspace = Path.of(System.getProperty("traqen.workspace", System.getProperty("user.dir"))).toRealPath();
        String[] outsideRepo = args(f); outsideRepo[2] = workspace.getParent().toString();
        IOException repoError = assertThrows(IOException.class, () -> Main.run(outsideRepo));
        assertTrue(repoError.getMessage().contains("repo-root must remain inside the workspace"), repoError.getMessage());
        String[] outsideInput = args(f);
        outsideInput[4] = workspace.getParent().resolve("fingerprints-must-not-read-" + UUID.randomUUID() + ".json").toString();
        IOException inputError = assertThrows(IOException.class, () -> Main.run(outsideInput));
        assertTrue(inputError.getMessage().contains("Files input must remain inside the workspace"), inputError.getMessage());
        assertFalse(Files.exists(f.output.getParent()));
    }

    @Test void rejectsRepositorySymlinkBeforeResolvingItsRealPath() throws Exception {
        Fixture f = fixture(); files(f);
        Path parent = directory(), alias = parent.resolve("archive-alias");
        Files.createSymbolicLink(alias, f.repo);
        Files.createDirectory(f.repo.resolve("nested"));
        for (Path repository : List.of(alias, alias.resolve("nested"))) {
            String[] args = args(f); args[2] = repository.toString();
            IOException error = assertThrows(IOException.class, () -> Main.run(args));
            assertTrue(error.getMessage().contains("Repository path must not contain symbolic links"), error.getMessage());
        }
        assertFalse(Files.exists(f.output.getParent()));
    }

    @Test void parseFailureKeepsOldOutputAndCreatesNoPartialDirectories() throws Exception {
        Fixture f = fixture(); source(f, FILE, "class Outer { broken syntax"); files(f, FILE);
        assertThrows(IOException.class, () -> run(f)); assertFalse(Files.exists(f.output.getParent()));
        Files.createDirectories(f.output.getParent()); Files.writeString(f.output, "keep this output\n");
        assertThrows(IOException.class, () -> run(f)); assertEquals("keep this output\n", Files.readString(f.output));
        try (var entries = Files.list(f.output.getParent())) { assertEquals(List.of(f.output), entries.toList()); }
    }

    @Test void overloadsKeepSeparateExactRangesAndHashes() throws Exception {
        Fixture f = fixture(); files(f, FILE);
        source(f, FILE, """
                class Outer {
                    int first(int n) {
                        return n;
                    }
                    int first(String text) {
                        return text.length();
                    }
                }
                """);
        JsonNode methods = run(f).path("files").get(0).path("methods");
        assertEquals(2, methods.size());
        assertEquals(2, methods.get(0).path("startLine").asInt()); assertEquals(4, methods.get(0).path("endLine").asInt());
        assertEquals(5, methods.get(1).path("startLine").asInt()); assertEquals(7, methods.get(1).path("endLine").asInt());
        assertNotEquals(hash(methods.get(0)), hash(methods.get(1)));
    }

    @Test void sameLineSameArityOverloadsHaveDistinctParameterTypes() throws Exception {
        Fixture f = fixture(); files(f, FILE);
        source(f, FILE, "package demo; class Outer { void run(){} void run(int x){} void run(String x){} }");
        JsonNode methods = run(f).path("files").get(0).path("methods");
        assertEquals(3, methods.size());
        Map<String, String> hashes = new TreeMap<>();
        for (JsonNode method : methods) {
            assertEquals("demo.Outer", method.path("className").asText());
            assertEquals("run", method.path("methodName").asText());
            assertEquals(1, method.path("startLine").asInt()); assertEquals(1, method.path("endLine").asInt());
            assertNull(hashes.put(method.path("parameterTypes").toString(), hash(method)));
        }
        assertEquals(Set.of("[]", "[\"int\"]", "[\"String\"]"), hashes.keySet());
        assertEquals(3, new HashSet<>(hashes.values()).size());
    }

    @Test void parameterTypesEraseNestedGenericsAndKeepQualifiedArraysAndVarargs() throws Exception {
        Fixture f = fixture(); files(f, FILE);
        source(f, FILE, """
                package demo;
                class Outer<T> {
                    class Inner<U> { }
                    void first(java.util.Map<String, java.util.List<Integer>>[] maps,
                            Outer<String>.Inner<java.util.List<Long>>[][] nested,
                            java.lang.String @Mark [] @Mark [] texts,
                            final int[] trailing[], T key,
                            java.util.List</* not identity */ ? extends Number>... values) { }
                }
                @interface Mark { }
                """);
        JsonNode method = method(run(f), "demo.Outer", "first");
        assertEquals(JSON.valueToTree(List.of("java.util.Map[]", "Outer.Inner[][]", "java.lang.String[][]",
                "int[][]", "T", "java.util.List[]")), method.path("parameterTypes"));
        String withGenerics = hash(method);
        source(f, FILE, """
                package demo;
                class Outer<T> {
                    class Inner<U> { }
                    void first(java.util.Map<Long, java.util.List<String>>[] maps,
                            Outer<Long>.Inner<java.util.List<String>>[][] nested,
                            java.lang.String @Mark [] @Mark [] texts,
                            final int[] trailing[], T key,
                            java.util.List</* not identity */ ? extends Long>... values) { }
                }
                @interface Mark { }
                """);
        JsonNode changed = method(run(f), "demo.Outer", "first");
        assertEquals(method.path("parameterTypes"), changed.path("parameterTypes"));
        assertNotEquals(withGenerics, hash(changed), "Erasure must never modify the original AST hashed for source identity");
    }

    @Test void rejectsMissingOrDirectoryInputs() throws Exception {
        Fixture f = fixture();
        assertThrows(IOException.class, () -> run(f));
        Files.createDirectory(f.files);
        assertThrows(IOException.class, () -> run(f));
        assertFalse(Files.exists(f.output.getParent()));
    }

    @Test void commandErrorsHaveNonzeroExitWithoutWritingOutput() throws Exception {
        Fixture f = fixture(); source(f, FILE, "class Outer { broken syntax"); files(f, FILE);
        // Maven already owns the sole JVM. The process-level exit is checked
        // serially after Maven exits in a separate CLI check.
        var bytes = new java.io.ByteArrayOutputStream();
        int code;
        try (var error = new java.io.PrintStream(bytes, true, StandardCharsets.UTF_8)) {
            code = Main.exitCode(args(f), error);
        }
        String output = bytes.toString(StandardCharsets.UTF_8);
        assertEquals(2, code);
        assertEquals(List.of("java.io.IOException", "\tat io.traqen.javaindex.Main.runInternal(Unknown Source)"),
                output.lines().toList());
        assertFalse(output.contains("Cannot parse Java source"));
        assertFalse(output.contains("broken syntax"));
        assertFalse(output.contains(FILE));
        assertFalse(output.contains(f.repo.toString()));
        assertFalse(Files.exists(f.output));
        assertFalse(Files.exists(f.output.getParent()));
    }

    @Test void successfulCommandReturnsZeroWithoutDiagnostics() throws Exception {
        Fixture f = fixture(); source(f, FILE, "class Outer { void ok() {} }"); files(f, FILE);
        var bytes = new java.io.ByteArrayOutputStream();
        try (var error = new java.io.PrintStream(bytes, true, StandardCharsets.UTF_8)) {
            assertEquals(0, Main.exitCode(args(f), error));
        }
        assertEquals("", bytes.toString(StandardCharsets.UTF_8));
        assertTrue(Files.isRegularFile(f.output));
        assertTrue(JSON.readTree(f.output.toFile()).path("files").isArray());
    }

    @Test void rejectsInvalidAndDuplicateCommandOptions() throws Exception {
        Fixture f = fixture(); files(f);
        for (String[] invalid : List.of(new String[]{"fingerprints"}, new String[]{"fingerprints", "--repo-root"},
                new String[]{"fingerprints", "--bad", "x"}, new String[]{"fingerprints", "--files-file", "a", "--files-file", "b"},
                new String[]{"fingerprints", "--repo-root", f.repo.toString(), "--out", f.output.toString()}))
            assertThrows(IllegalArgumentException.class, () -> Main.run(invalid));
        assertFalse(Files.exists(f.output));
    }
}
