package io.traqen.javaindex;

import com.fasterxml.jackson.databind.ObjectMapper;
import java.io.IOException;
import java.nio.file.*;
import java.util.*;
import org.junit.jupiter.api.Test;
import static org.junit.jupiter.api.Assertions.*;
import static io.traqen.javaindex.IndexDocument.object;

class XmlMapperDiagnosticsTest {
    private static final String COMMIT = "a".repeat(40);
    private static final ObjectMapper JSON = new ObjectMapper();
    private static Path directory() throws IOException {
        Path base = Path.of("target", "tmp").toAbsolutePath();
        Files.createDirectories(base);
        return Files.createTempDirectory(base, "t87-xml-");
    }
    private static Path snapshot(Path base) throws IOException {
        Path file = base.resolve("snapshot/src/main/java/p/Mapper.java");
        Files.createDirectories(file.getParent());
        Files.writeString(file, "package p; public interface Mapper { void find(); }");
        return base.resolve("snapshot");
    }
    private static Map<String, Object> metadata(Path root) throws IOException {
        return object("version", 1, "sourceCommit", COMMIT, "javaManifestSha256", XmlMapperDiagnostics.javaManifest(root),
                "mapperFileCount", 1, "statementCount", 1, "mappers", List.of(object("file", "src/main/resources/mapper/Mapper.xml", "sha256", "b".repeat(64),
                "namespace", "p.Mapper", "statements", List.of(object("id", "find", "kind", "select")))));
    }
    private static Path write(Path base, Map<String, Object> data) throws IOException {
        Path file = base.resolve("metadata-" + UUID.randomUUID() + ".json");
        Files.write(file, JSON.writeValueAsBytes(data));
        return file;
    }
    private static Map<String, Object> graph() {
        return object("nodes", List.of(object("id", "java:p.Mapper#find()", "kind", "symbol", "symbolKind", "method", "className", "p.Mapper", "methodName", "find",
                "evidence", object("file", "src/main/java/p/Mapper.java", "startLine", 1, "endLine", 1))), "edges", List.of(), "diagnostics", List.of());
    }
    private static void invalid(Path input, Path root, Path workspace) {
        IOException error = assertThrows(IOException.class, () -> XmlMapperDiagnostics.read(input, root, workspace, COMMIT));
        assertEquals("Invalid project metadata; XML/SQL content was not read by the analyzer", error.getMessage());
        assertNull(error.getCause(), "No JSON/source values in causes");
    }

    @Test void validatedCountsAddOneProjectWarningAndNeverReadXmlOrChangeObjects() throws Exception {
        Path base = directory(), root = snapshot(base);
        var data = metadata(root);
        var proof = XmlMapperDiagnostics.read(write(base, data), root, base, COMMIT);
        var graph = graph(); Object nodes = graph.get("nodes"), edges = graph.get("edges");
        XmlMapperDiagnostics.enrich(graph, proof);
        var diagnostics = StaticSourceFacts.maps(graph.get("diagnostics"));
        assertEquals(1, diagnostics.size()); assertEquals("XML_SQL_NOT_PARSED", diagnostics.get(0).get("code"));
        assertTrue(diagnostics.get(0).get("message").toString().contains("XML 文件 1 个，SQL 语句 1 个"));
        assertSame(nodes, graph.get("nodes")); assertSame(edges, graph.get("edges"));
        assertFalse(Files.exists(root.resolve("src/main/resources/mapper/Mapper.xml")), "XML does not enter Java-only snapshot");
    }

    @Test void databaseVariantsRemainCountedWithoutDisclosingTheirValues() throws Exception {
        Path base = directory(), root = snapshot(base); var m = metadata(root);
        var statement = object("id", "find", "kind", "select");
        m.put("statementCount", 3);
        m.put("mappers", List.of(object("file", "Mapper.xml", "sha256", "b".repeat(64), "namespace", "p.Mapper",
                "statements", List.of(statement, statement, statement))));
        var proof = XmlMapperDiagnostics.read(write(base, m), root, base, COMMIT);
        assertEquals(3, proof.statementCount()); assertEquals(3, proof.mappers().get(0).statements().size());
        var document = graph(); XmlMapperDiagnostics.enrich(document, proof);
        assertEquals(1, StaticSourceFacts.maps(document.get("diagnostics")).size());
        assertTrue(StaticSourceFacts.maps(document.get("diagnostics")).get(0).get("message").toString().contains("SQL 语句 3 个"));
        assertFalse(JSON.writeValueAsString(m).contains("databaseId"));
    }

    @Test void noXmlAndMethodsWithKnownTableDoNotWarn() throws Exception {
        Path base = directory(), root = snapshot(base);
        var graph = graph();
        XmlMapperDiagnostics.enrich(graph, new XmlMapperDiagnostics.Metadata(0, 0, List.of()));
        assertTrue(StaticSourceFacts.maps(graph.get("diagnostics")).isEmpty());
        var nodes = new ArrayList<>(StaticSourceFacts.maps(graph.get("nodes")));
        nodes.get(0).put("dataOperation", object("table", "table:known"));
        nodes.add(object("id", "table:known", "kind", "table")); graph.put("nodes", nodes);
        XmlMapperDiagnostics.enrich(graph, XmlMapperDiagnostics.read(write(base, metadata(root)), root, base, COMMIT));
        assertTrue(StaticSourceFacts.maps(graph.get("diagnostics")).isEmpty());
    }

    @Test void wrongCommitOrChangedJavaManifestFailsClosed() throws Exception {
        Path base = directory(), root = snapshot(base); var m = metadata(root);
        m.put("sourceCommit", "c".repeat(40)); invalid(write(base, m), root, base);
        m.put("sourceCommit", COMMIT); Path input = write(base, m);
        Files.writeString(root.resolve("src/main/java/p/Mapper.java"), "package p; interface Mapper { void changed(); }");
        invalid(input, root, base);
    }

    @Test void unknownSqlFieldDuplicateJsonKeyAndBadCountsAreNotLeaked() throws Exception {
        Path base = directory(), root = snapshot(base); var m = metadata(root);
        m.put("sql", "SYNTHETIC_SECRET_NOT_IN_ERROR"); invalid(write(base, m), root, base);
        m = metadata(root); m.put("statementCount", 2); invalid(write(base, m), root, base);
        Path duplicate = base.resolve("duplicate.json");
        Files.writeString(duplicate, "{\"version\":1,\"version\":2,\"secret\":\"SYNTHETIC_SECRET_NOT_IN_ERROR\"}");
        invalid(duplicate, root, base);
    }

    @Test void metadataInsideSnapshotOutsideWorkspaceAndLinkedInputsAreRejected() throws Exception {
        Path base = directory(), root = snapshot(base); var m = metadata(root);
        invalid(write(root, m), root, base);
        Path outside = directory(); invalid(write(outside, m), root, base);
        Path real = write(base, m), hard = base.resolve("hard.json");
        if (Files.getFileStore(real).supportsFileAttributeView("unix")) {
            Files.createLink(hard, real); invalid(hard, root, base);
        }
        // NTFS plugin input is independently rejected by native assertPrivateFile before Java.
    }

    @Test void unsafePathsAndExtraStatementDataAreRejected() throws Exception {
        Path base = directory(), root = snapshot(base);
        for (String bad : List.of("../escape.xml", "/root.xml", "a\\b.xml", "a/./b.xml", ".git/config.xml", "a:b.xml")) {
            var m = metadata(root);
            m.put("mappers", List.of(object("file", bad, "sha256", "b".repeat(64), "namespace", "p.Mapper",
                    "statements", List.of(object("id", "find", "kind", "select")))));
            invalid(write(base, m), root, base);
        }
        var m = metadata(root);
        m.put("mappers", List.of(object("file", "Mapper.xml", "sha256", "b".repeat(64), "namespace", "p.Mapper",
                "statements", List.of(object("id", "find", "kind", "select", "sql", "SYNTHETIC_VALUE")))));
        invalid(write(base, m), root, base);
    }

    @Test void realArchiveMainConsumesMetadataAndKeepsNoConfigBoundary() throws Exception {
        Path base = directory(), root = snapshot(base), input = write(base, metadata(root)), out = base.resolve("index.json");
        // Main workspace defaults to this owned worktree; both source and metadata are beneath it.
        Main.run(new String[]{"index", "--repo-root", root.toString(), "--archive-commit", COMMIT,
                "--all-methods", "--discover-roots", "--no-config-values", "--project-metadata", input.toString(), "--out", out.toString()});
        var doc = JSON.readTree(out.toFile());
        assertTrue(doc.path("diagnostics").findValuesAsText("code").contains("XML_SQL_NOT_PARSED"));
        assertThrows(IOException.class, () -> Main.run(new String[]{"index", "--repo-root", root.toString(), "--archive-commit", COMMIT,
                "--all-methods", "--discover-roots", "--no-config-values", "--project-metadata", input.toString(), "--out", input.toString()}));
    }
}
