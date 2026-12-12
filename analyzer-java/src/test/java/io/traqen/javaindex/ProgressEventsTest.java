package io.traqen.javaindex;

import com.fasterxml.jackson.databind.ObjectMapper;
import com.github.javaparser.StaticJavaParser;
import java.nio.file.*;
import java.util.*;
import org.junit.jupiter.api.AfterEach;
import org.junit.jupiter.api.Test;
import org.junit.jupiter.api.io.TempDir;
import static org.junit.jupiter.api.Assertions.*;

class ProgressEventsTest {
    @TempDir Path temp;
    @AfterEach void clear() { ProgressEvents.reset(); }

    @Test void metadataCountsEachAuthorizedFileOnceAndNeverMutatesTheIndex() throws Exception {
        Path root = temp.resolve("repo"), main = root.resolve("src/main/java/p/A.java"), test = root.resolve("src/test/java/p/ATest.java");
        Files.createDirectories(main.getParent()); Files.createDirectories(test.getParent());
        Files.writeString(main, "package p; class A implements Api { public void one() {} } interface Api { void one(); }");
        Files.writeString(test, "package p; class ATest { void verifies() {} }");
        Path output = temp.resolve("progress.json");
        var document = new LinkedHashMap<String,Object>();
        document.put("nodes", List.of(Map.of("kind","entrypoint","protocol","http"), Map.of("kind","entrypoint","protocol","job"), Map.of("kind","table"), Map.of("kind","test")));
        byte[] original = IndexDocument.bytes(document);
        ProgressEvents.begin(output, root, List.of("src/main/java"), List.of("src/test/java"));
        var unit = StaticJavaParser.parse(main);
        ProgressEvents.parsed(main, unit); ProgressEvents.parsed(main, unit);
        ProgressEvents.parsed(test, StaticJavaParser.parse(test));
        ProgressEvents.stage("symbol-linking", "running"); ProgressEvents.finish(document);
        var json = new ObjectMapper().readTree(Files.readAllBytes(output));
        assertEquals(2, json.path("scale").path("javaFiles").asInt());
        assertEquals(2, json.path("scale").path("classes").asInt());
        assertEquals(1, json.path("scale").path("javaInterfaces").asInt());
        assertEquals(3, json.path("scale").path("methods").asInt());
        for (String name : List.of("httpEndpoints", "scheduledJobs", "tables", "tests")) assertEquals(1, json.path("scale").path(name).asInt());
        assertEquals(2, json.path("stages").get(0).path("completed").asInt());
        assertArrayEquals(original, IndexDocument.bytes(document));
    }

    @Test void symbolCountersStayNumericAndLatestValuesFlushWithoutChangingTheIndex() throws Exception {
        Path root = temp.resolve("repo"), output = temp.resolve("metrics.json");
        Files.createDirectories(root);
        ProgressEvents.symbolMetrics(1, 1, 1, 1, 1); // Disabled is a no-op.
        assertFalse(Files.exists(output));
        var document = Map.<String,Object>of("nodes", List.of());
        byte[] original = IndexDocument.bytes(document);
        ProgressEvents.begin(output, root, List.of(), List.of());
        ProgressEvents.symbolMetrics(128, 80, 20, 48, 64);
        ProgressEvents.symbolMetrics(256, 100, 25, 156, 128);
        ProgressEvents.mapperMetrics(20, 40, 3);
        ProgressEvents.finish(document);
        var scale = new ObjectMapper().readTree(Files.readAllBytes(output)).path("scale");
        var expected = Map.of("implementationCandidateVisits", 256L,
                "implementationAncestorAttempts", 100L, "implementationAncestorFailures", 25L,
                "implementationAncestorNegativeHits", 156L, "implementationSubtypeMemoHits", 128L,
                "mapperEntityAttempts", 20L, "mapperEntityCacheHits", 40L, "mapperEntityFailures", 3L);
        for (var entry : expected.entrySet()) {
            assertTrue(scale.path(entry.getKey()).isIntegralNumber());
            assertEquals(entry.getValue().longValue(), scale.path(entry.getKey()).asLong());
        }
        assertArrayEquals(original, IndexDocument.bytes(document));
    }

    @Test void linkedSourceRootsFailClosedWithoutReadingTheirJavaFiles() throws Exception {
        Path root = temp.resolve("repo"), external = temp.resolve("outside");
        Files.createDirectories(root.resolve("src/main")); Files.createDirectories(external);
        Files.writeString(external.resolve("Secret.java"), "class Secret {} ");
        Files.createSymbolicLink(root.resolve("src/main/java"), external);
        assertThrows(java.io.IOException.class, () -> ProgressEvents.begin(temp.resolve("progress.json"), root, List.of("src/main/java"), List.of()));
    }
}
