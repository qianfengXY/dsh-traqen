package io.traqen.javaindex;

import java.io.IOException;
import java.nio.charset.StandardCharsets;
import java.nio.file.*;
import java.util.*;
import org.junit.jupiter.api.Test;
import static org.junit.jupiter.api.Assertions.*;

class ConfigFilesTest {
    private static final String SECRET = "NEVER_EXPOSE_CONFIGURATION_VALUE_7391";
    private static final String PARSE_MESSAGE = "Configuration file could not be parsed safely; no definitions were retained";

    private static Path workspace() throws IOException {
        Path parent = Path.of("target/tmp");
        Files.createDirectories(parent);
        return Files.createTempDirectory(parent, "config-files-").toAbsolutePath().normalize();
    }

    private static Path file(Path root, String name, String text) throws IOException {
        Path path = root.resolve(name);
        Files.createDirectories(path.getParent());
        return Files.writeString(path, text);
    }

    private static Map<String, Object> evidence(String file, int start, int end) {
        return IndexDocument.object("file", file, "startLine", start, "endLine", end);
    }

    private static Map<String, Object> evidence(String file, int line) { return evidence(file, line, line); }

    private static void assertParseError(ConfigFiles parsed, String name) {
        assertEquals(List.of(IndexDocument.object("code", "CONFIG_FILE_PARSE_ERROR", "message", PARSE_MESSAGE,
                "evidence", evidence(name, 1))), parsed.diagnostics());
    }

    private static String output(ConfigFiles parsed, String... requests) throws IOException {
        Map<String, Object> document = IndexDocument.object("files", parsed.files(), "diagnostics", parsed.diagnostics());
        List<Object> found = new ArrayList<>();
        for (String request : requests) {
            found.add(parsed.definitions(request, false));
            found.add(parsed.definitions(request, true));
        }
        document.put("definitions", found);
        return new String(IndexDocument.bytes(document), StandardCharsets.UTF_8);
    }

    @Test void noAuthorizationDoesNotEvenInspectTheRepository() throws Exception {
        ConfigFiles parsed = ConfigFiles.read(Path.of("not-an-existing-repository"), List.of());
        assertEquals(List.of(), parsed.files());
        assertEquals(List.of(), parsed.definitions("anything", true));
        assertEquals(List.of(), parsed.diagnostics());
    }

    @Test void onlyExplicitFilesAreReadAndPathsAreNormalizedSortedAndDeduplicated() throws Exception {
        Path root = workspace();
        file(root, "z.properties", "z = " + SECRET + "\n");
        file(root, "config/a.yml", "a: " + SECRET + "\n");
        file(root, "application.yaml", "unauthorized: [broken\n");
        Files.createSymbolicLink(root.resolve("imported.yaml"), root.resolve("missing-private-file"));
        ConfigFiles parsed = ConfigFiles.read(root, List.of("z.properties", "./config/a.yml", "config/./a.yml", "z.properties"));
        assertEquals(List.of("config/a.yml", "z.properties"), parsed.files());
        assertEquals(List.of(), parsed.diagnostics());
        assertEquals(List.of(evidence("config/a.yml", 1)), parsed.definitions("a", false));
        assertEquals(List.of(), parsed.definitions("unauthorized", false));
        assertFalse(output(parsed, "a", "z").contains(SECRET));
    }

    @Test void yamlNestedKeysMultiDocumentsCommentsAndBlockScalarsHaveActualKeyLines() throws Exception {
        Path root = workspace();
        file(root, "application.yaml", """
                # not.a.key: ignored
                service:
                  user-name: ignored # not.another.key: ignored
                  message: |
                    fake.key: NEVER_EXPOSE_CONFIGURATION_VALUE_7391
                    nested: ignored
                  folded: >-
                    also.not.a.key: ignored
                ---
                service:
                  userName: ignored
                ...
                """);
        ConfigFiles parsed = ConfigFiles.read(root, List.of("application.yaml"));
        assertEquals(List.of(), parsed.diagnostics());
        assertEquals(List.of(evidence("application.yaml", 3), evidence("application.yaml", 11)),
                parsed.definitions("SERVICE.user_name", false));
        assertEquals(List.of(evidence("application.yaml", 4)), parsed.definitions("service.message", false));
        assertEquals(List.of(evidence("application.yaml", 7)), parsed.definitions("service.folded", false));
        for (String absent : List.of("fake.key", "service.fake.key", "service.nested", "also.not.a.key", "not.a.key"))
            assertEquals(List.of(), parsed.definitions(absent, true));
        assertFalse(output(parsed, "service", "service.message").contains(SECRET));
    }

    @Test void yamlFlowMappingsQuotedEscapedKeysAndDottedKeysAreSupported() throws Exception {
        Path root = workspace();
        file(root, "flow.yml", """
                {"app": {"quoted:key": ignored, 'single''quote': ignored,
                  "user\\u002dname": ignored, "dotted.name": ignored}, 'hash#key': ignored}
                """);
        ConfigFiles parsed = ConfigFiles.read(root, List.of("flow.yml"));
        assertEquals(List.of(), parsed.diagnostics());
        assertEquals(List.of(evidence("flow.yml", 1)), parsed.definitions("app.quoted:key", false));
        assertEquals(List.of(evidence("flow.yml", 1)), parsed.definitions("app.single'quote", false));
        assertEquals(List.of(evidence("flow.yml", 2)), parsed.definitions("APP.user_name", false));
        assertEquals(List.of(evidence("flow.yml", 2)), parsed.definitions("app.dotted.name", false));
        assertEquals(List.of(evidence("flow.yml", 2)), parsed.definitions("hash#key", false));
        // Several matching keys on one physical line are one piece of line-level evidence.
        assertEquals(List.of(evidence("flow.yml", 1), evidence("flow.yml", 2)), parsed.definitions("app", true));
    }

    @Test void yamlSequencesAndNestedFlowListsUseIndexedPathsWithoutScalarText() throws Exception {
        Path root = workspace();
        file(root, "lists.yaml", """
                servers:
                  - host-name: ignored
                    ports: [NEVER_EXPOSE_CONFIGURATION_VALUE_7391, ignored]
                  - hostName: ignored
                matrix: [[ignored, ignored]]
                """);
        ConfigFiles parsed = ConfigFiles.read(root, List.of("lists.yaml"));
        assertEquals(List.of(), parsed.diagnostics());
        assertEquals(List.of(evidence("lists.yaml", 2)), parsed.definitions("servers[0].host_name", false));
        assertEquals(List.of(evidence("lists.yaml", 4)), parsed.definitions("servers[1].hostname", false));
        assertEquals(List.of(evidence("lists.yaml", 3)), parsed.definitions("servers[0].ports[0]", false));
        assertEquals(List.of(evidence("lists.yaml", 3)), parsed.definitions("servers[0].ports[1]", false));
        assertEquals(List.of(evidence("lists.yaml", 5)), parsed.definitions("matrix[0][1]", false));
        assertEquals(List.of(evidence("lists.yaml", 1), evidence("lists.yaml", 2), evidence("lists.yaml", 3),
                evidence("lists.yaml", 4)), parsed.definitions("SERVERS", true));
        assertFalse(output(parsed, "servers", "matrix").contains(SECRET));
    }

    @Test void dynamicPrefixRespectsSegmentAndListBoundariesAndOrdinaryKeysAreExact() throws Exception {
        Path root = workspace();
        file(root, "prefix.properties", "app.key=ignored\napp.key.child=ignored\napp.key[0]=ignored\n"
                + "app.keyed=ignored\napp.other=ignored\nappkey=ignored\n");
        ConfigFiles parsed = ConfigFiles.read(root, List.of("prefix.properties"));
        assertEquals(List.of(evidence("prefix.properties", 1)), parsed.definitions("APP.KEY", false));
        assertEquals(List.of(evidence("prefix.properties", 1), evidence("prefix.properties", 2),
                evidence("prefix.properties", 3)), parsed.definitions("APP.KEY", true));
        assertEquals(List.of(), parsed.definitions("app.k", true));
        assertEquals(List.of(), parsed.definitions("", true));
        assertEquals(List.of(), parsed.definitions(null, true));
    }

    @Test void yamlRootSequencesAndEmptyDocumentsAreSupported() throws Exception {
        Path root = workspace();
        file(root, "root.yaml", "---\n# empty\n---\n- first: ignored\n- [ignored, ignored]\n---\n");
        ConfigFiles parsed = ConfigFiles.read(root, List.of("root.yaml"));
        assertEquals(List.of(), parsed.diagnostics());
        assertEquals(List.of(evidence("root.yaml", 4)), parsed.definitions("[0].first", false));
        assertEquals(List.of(evidence("root.yaml", 5)), parsed.definitions("[1][1]", false));
        file(root, "empty.properties", "# comment\n  ! another\n\n");
        assertEquals(List.of(), ConfigFiles.read(root, List.of("empty.properties")).diagnostics());
    }

    @Test void yamlTagsAreComposedOnlyAndImportsAndIncludesNeverExpandAuthorization() throws Exception {
        Path root = workspace();
        file(root, "tags.yml", """
                spring:
                  config:
                    import: unauthorized.yaml
                value: !include unauthorized.yaml
                """);
        // If either scalar is followed or interpreted as a resource, this link must make the test fail.
        Files.createSymbolicLink(root.resolve("unauthorized.yaml"), root.resolve("not-present"));
        ConfigFiles parsed = ConfigFiles.read(root, List.of("tags.yml"));
        assertEquals(List.of("tags.yml"), parsed.files());
        assertEquals(List.of(), parsed.diagnostics());
        assertEquals(List.of(evidence("tags.yml", 3)), parsed.definitions("spring.config.import", false));
        assertEquals(List.of(), parsed.definitions("unauthorized", true));
        assertFalse(output(parsed, "spring", "value").contains(SECRET));
    }

    @Test void explicitJavaTagsAreRejectedWithoutConstructingObjectsOrExposingValues() throws Exception {
        Path root = workspace();
        file(root, "java-tag.yml", "earlier: ignored\nobject: !!java/object:java.lang.ProcessBuilder [" + SECRET + "]\n");
        ConfigFiles parsed = ConfigFiles.read(root, List.of("java-tag.yml"));
        assertParseError(parsed, "java-tag.yml");
        assertEquals(List.of(), parsed.definitions("earlier", false));
        assertFalse(output(parsed, "object").contains(SECRET));
        assertFalse(output(parsed, "object").contains("ProcessBuilder"));
    }

    @Test void everyScalarTypeStaysOutOfAllPublicOutputs() throws Exception {
        Path root = workspace();
        file(root, "scalars.yml", "plain: " + SECRET + "\nsingle: '" + SECRET + "'\ndouble: \"" + SECRET
                + "\"\nboolean: true\nnumber: 123456789\nnullValue: null\n"
                + "literal: |\n  " + SECRET + "\nfolded: >\n  " + SECRET + "\n"
                + "list: [" + SECRET + "]\n");
        file(root, "scalar.properties", "plain=" + SECRET + "\nescaped=" + SECRET
                + "\\t\\u0041\ncontinued=" + SECRET + "\\\n  " + SECRET + "\n");
        ConfigFiles parsed = ConfigFiles.read(root, List.of("scalars.yml", "scalar.properties"));
        assertEquals(List.of(), parsed.diagnostics());
        String json = output(parsed, "plain", "single", "double", "boolean", "number", "nullValue", "literal", "folded", "list", "escaped", "continued");
        assertFalse(json.contains(SECRET));
        assertFalse(json.contains("123456789"));
        assertFalse(json.contains("true"));
        for (String name : List.of("plain", "single", "double", "boolean", "number", "nullValue", "literal", "folded", "list")) {
            for (Map<String, Object> definition : parsed.definitions(name, true))
                assertEquals(List.of("file", "startLine", "endLine"), new ArrayList<>(definition.keySet()));
        }
    }

    @Test void propertiesSeparatorsEscapesUnicodeWhitespaceAndDuplicateKeysAreSupported() throws Exception {
        Path root = workspace();
        file(root, "keys.properties", "# ignored=ignored\r\n  ! ignored: ignored\r\n"
                + " app.user\\-name : ignored\r\napp.user_name=ignored\r\n"
                + "escaped\\ key\\:part\\=end = ignored\r\n"
                + "unicode.\\u006bey=ignored\r\n"
                + "hash\\#bang\\! = ignored\r\n"
                + "tabs\\tand\\nnewlines\\rand\\fformfeeds ignored\r\n"
                + "no-value\r\nempty=\r\n=ignored\r\n");
        ConfigFiles parsed = ConfigFiles.read(root, List.of("keys.properties"));
        assertEquals(List.of(), parsed.diagnostics());
        assertEquals(List.of(evidence("keys.properties", 3), evidence("keys.properties", 4)), parsed.definitions("App.UserName", false));
        assertEquals(List.of(evidence("keys.properties", 5)), parsed.definitions("escaped key:part=end", false));
        assertEquals(List.of(evidence("keys.properties", 6)), parsed.definitions("unicode.key", false));
        assertEquals(List.of(evidence("keys.properties", 7)), parsed.definitions("hash#bang!", false));
        assertEquals(List.of(evidence("keys.properties", 8)), parsed.definitions("tabs\tand\nnewlines\rand\fformfeeds", false));
        assertEquals(List.of(evidence("keys.properties", 9)), parsed.definitions("no-value", false));
        assertEquals(List.of(evidence("keys.properties", 10)), parsed.definitions("empty", false));
    }

    @Test void propertiesKeyContinuationsHaveKeyRangesButValueContinuationsDoNot() throws Exception {
        Path root = workspace();
        file(root, "continuation.properties", "app.lo\\\n  ng\\\n\t-key=" + SECRET + "\\\n"
                + "  fake.key=ignored\\\n  !still.value=ignored\nnext: ignored\n"
                + "last=ignored\\");
        ConfigFiles parsed = ConfigFiles.read(root, List.of("continuation.properties"));
        assertEquals(List.of(), parsed.diagnostics());
        assertEquals(List.of(evidence("continuation.properties", 1, 3)), parsed.definitions("app.longKey", false));
        assertEquals(List.of(), parsed.definitions("fake.key", false));
        assertEquals(List.of(), parsed.definitions("!still.value", false));
        assertEquals(List.of(evidence("continuation.properties", 6)), parsed.definitions("next", false));
        assertEquals(List.of(evidence("continuation.properties", 7)), parsed.definitions("last", false));
        assertFalse(output(parsed, "app", "next", "last").contains(SECRET));
    }

    @Test void propertiesEvenBackslashesDoNotContinueAndValuesAreNeverUnescaped() throws Exception {
        Path root = workspace();
        file(root, "slash.properties", "literal\\\\=ignored\\\\\nnext=\\uNOTHEX_" + SECRET + "\n"
                + "unicode.\\u00\\\n  61=ignored\n"
                + "# comment ending in slash\\\nvisible=ignored\n");
        ConfigFiles parsed = ConfigFiles.read(root, List.of("slash.properties"));
        assertEquals(List.of(), parsed.diagnostics());
        assertEquals(List.of(evidence("slash.properties", 1)), parsed.definitions("literal\\", false));
        assertEquals(List.of(evidence("slash.properties", 2)), parsed.definitions("next", false));
        assertEquals(List.of(evidence("slash.properties", 3, 4)), parsed.definitions("unicode.a", false));
        assertEquals(List.of(evidence("slash.properties", 6)), parsed.definitions("visible", false));
        assertFalse(output(parsed, "literal\\", "next").contains(SECRET));
    }

    @Test void malformedPropertiesKeyIsSanitizedAndDiscardsEarlierDefinitions() throws Exception {
        for (String key : List.of("bad.\\u12", "bad.\\u12G4", "bad.\\uu0041")) {
            Path root = workspace();
            file(root, "bad.properties", "earlier=ignored\n" + key + "=" + SECRET + "\n");
            ConfigFiles parsed = ConfigFiles.read(root, List.of("bad.properties"));
            assertParseError(parsed, "bad.properties");
            assertEquals(List.of(), parsed.definitions("earlier", false));
            assertFalse(output(parsed, "earlier", key).contains(SECRET));
            assertFalse(output(parsed).contains(key));
        }
    }

    @Test void malformedYamlNeverLeaksParserTextValuesOrPartialDefinitionsFromAnyDocument() throws Exception {
        for (String malformed : List.of("broken: [" + SECRET, "broken: \"\\q" + SECRET + "\"",
                "broken:\n\tvalue: " + SECRET, SECRET + ": [unclosed")) {
            Path root = workspace();
            file(root, "bad.yaml", "earlier: ignored\n---\n" + malformed + "\n");
            ConfigFiles parsed = ConfigFiles.read(root, List.of("bad.yaml"));
            assertParseError(parsed, "bad.yaml");
            assertEquals(List.of(), parsed.definitions("earlier", false));
            String json = output(parsed, "earlier");
            assertFalse(json.contains(SECRET));
            assertFalse(json.contains("while parsing"));
            assertFalse(json.contains("line 3"));
            assertFalse(json.contains(root.toString()));
        }
    }

    @Test void unsupportedAliasesMergesCyclesComplexKeysAndScalarDocumentsAreConservative() throws Exception {
        for (String unsupported : List.of("a: &anchor {x: ignored}\nb: *anchor\n",
                "a: &anchor ignored\nb: *anchor\n", "a: &anchor {self: *anchor}\n",
                "defaults: &defaults {x: ignored}\nmerged: {<<: *defaults}\n",
                "? [complex, key]\n: " + SECRET + "\n", SECRET + "\n")) {
            Path root = workspace();
            file(root, "unsupported.yml", unsupported);
            ConfigFiles parsed = ConfigFiles.read(root, List.of("unsupported.yml"));
            assertParseError(parsed, "unsupported.yml");
            assertEquals(List.of(), parsed.definitions("a", true));
            assertFalse(output(parsed, "a", "defaults").contains(SECRET));
        }
    }

    @Test void resourceLimitsAndInvalidUtf8UseTheSameNonLeakingDiagnostic() throws Exception {
        Path root = workspace();
        file(root, "large.yaml", "key: " + SECRET.repeat(100_000));
        file(root, "deep.yaml", "key: " + "[".repeat(80) + SECRET + "]".repeat(80) + "\n");
        Files.write(root.resolve("bad.properties"), new byte[] { 'k', '=', (byte) 0xc3, (byte) 0x28 });
        for (String name : List.of("large.yaml", "deep.yaml", "bad.properties")) {
            ConfigFiles parsed = ConfigFiles.read(root, List.of(name));
            assertParseError(parsed, name);
            assertEquals(List.of(), parsed.definitions("key", true));
            assertFalse(output(parsed, "key").contains(SECRET));
        }
    }

    @Test void badFileDoesNotEraseOtherFilesAndAllOutputIsDeterministicallySorted() throws Exception {
        Path root = workspace();
        file(root, "z.yml", "a: ignored\na: ignored\n");
        file(root, "b.yml", "bad: [" + SECRET);
        file(root, "a.properties", "a=ignored\n");
        file(root, "c.yml", "bad: [" + SECRET);
        ConfigFiles first = ConfigFiles.read(root, List.of("z.yml", "c.yml", "a.properties", "b.yml", "z.yml"));
        ConfigFiles second = ConfigFiles.read(root, List.of("b.yml", "c.yml", "a.properties", "z.yml"));
        assertEquals(List.of(evidence("a.properties", 1), evidence("z.yml", 1), evidence("z.yml", 2)), first.definitions("a", false));
        assertEquals(List.of("b.yml", "c.yml"), first.diagnostics().stream()
                .map(problem -> ((Map<?, ?>) problem.get("evidence")).get("file")).toList());
        assertEquals(output(first, "a"), output(second, "a"));
    }

    @Test void returnedCollectionsAreImmutableAndCarryOnlyEvidence() throws Exception {
        Path root = workspace();
        file(root, "ok.yaml", "key: ignored\n");
        file(root, "bad.yaml", "bad: [");
        ConfigFiles parsed = ConfigFiles.read(root, List.of("ok.yaml", "bad.yaml"));
        assertThrows(UnsupportedOperationException.class, () -> parsed.files().add("other.yaml"));
        assertThrows(UnsupportedOperationException.class, () -> parsed.definitions("key", false).clear());
        assertThrows(UnsupportedOperationException.class, () -> parsed.definitions("key", false).get(0).put("value", SECRET));
        assertThrows(UnsupportedOperationException.class, () -> parsed.diagnostics().clear());
        assertThrows(UnsupportedOperationException.class, () -> parsed.diagnostics().get(0).put("message", SECRET));
    }

    @Test void canonicalSpellingIsLocaleIndependentAndKeepsHierarchyAndIndexes() {
        Locale previous = Locale.getDefault();
        try {
            Locale.setDefault(Locale.forLanguageTag("tr-TR"));
            assertEquals("app.itemname[0].id", ConfigFiles.canonical("APP.item-Name[0].I_D"));
            assertNotEquals(ConfigFiles.canonical("app.key"), ConfigFiles.canonical("appkey"));
        } finally {
            Locale.setDefault(previous);
        }
    }

    @Test void rejectsAbsoluteTraversalBackslashDrivePathsMissingFilesDirectoriesAndOtherTypes() throws Exception {
        Path root = workspace();
        file(root, "allowed.yml", "key: " + SECRET + "\n");
        file(root, "other.txt", "key: " + SECRET + "\n");
        Files.createDirectories(root.resolve("directory.yaml"));
        for (String rejected : List.of(root.resolve("allowed.yml").toString(), "../outside.yml", "sub/../allowed.yml",
                "sub\\allowed.yml", "C:/allowed.yml", "C:\\allowed.yml", "//server/allowed.yml", "", " ",
                "other.txt", "missing.yml", "directory.yaml", "bad\u0000path.yml")) {
            IOException error = assertThrows(IOException.class, () -> ConfigFiles.read(root, List.of(rejected)), rejected);
            assertEquals("Config files must be ordinary repository-relative YAML or properties files", error.getMessage());
            assertNull(error.getCause());
            assertFalse(error.toString().contains(SECRET));
            assertFalse(error.toString().contains(root.toString()));
        }
    }

    @Test void rejectsFileDirectoryAndRepositorySymlinksIncludingLinksInsideTheRepository() throws Exception {
        Path parent = workspace(), root = parent.resolve("repo");
        file(root, "real/config.yml", "key: " + SECRET + "\n");
        Files.createSymbolicLink(root.resolve("file-link.yml"), root.resolve("real/config.yml"));
        Files.createSymbolicLink(root.resolve("dir-link"), root.resolve("real"));
        Files.createSymbolicLink(root.resolve("broken.yml"), root.resolve("missing.yml"));
        Files.createSymbolicLink(parent.resolve("repo-link"), root);
        file(parent, "outside.yml", "key: " + SECRET + "\n");
        Files.createSymbolicLink(root.resolve("outside.yml"), parent.resolve("outside.yml"));
        for (String name : List.of("file-link.yml", "dir-link/config.yml", "broken.yml", "outside.yml"))
            assertThrows(IOException.class, () -> ConfigFiles.read(root, List.of(name)));
        assertThrows(IOException.class, () -> ConfigFiles.read(parent.resolve("repo-link"), List.of("real/config.yml")));
    }

    @Test void repositoryOutsideConfiguredWorkspaceIsRejectedWithoutReadingValues() throws Exception {
        Path parent = workspace(), root = parent.resolve("repo"), authorizedWorkspace = parent.resolve("authorized");
        file(root, "config.yml", "key: " + SECRET + "\n");
        Files.createDirectories(authorizedWorkspace);
        String old = System.getProperty("traqen.workspace");
        try {
            System.setProperty("traqen.workspace", authorizedWorkspace.toString());
            IOException error = assertThrows(IOException.class, () -> ConfigFiles.read(root, List.of("config.yml")));
            assertNull(error.getCause());
            assertFalse(error.toString().contains(SECRET));
            assertFalse(error.toString().contains(root.toString()));
        } finally {
            if (old == null) System.clearProperty("traqen.workspace");
            else System.setProperty("traqen.workspace", old);
        }
    }
}
