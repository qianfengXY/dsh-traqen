package io.traqen.javaindex;

import com.fasterxml.jackson.databind.*;
import com.networknt.schema.*;
import java.nio.file.*;
import java.util.*;
import org.junit.jupiter.params.ParameterizedTest;
import org.junit.jupiter.params.provider.ValueSource;
import static org.junit.jupiter.api.Assertions.*;

/** Full independent JSON goldens, not snapshots recorded from the analyzer. */
class PrefixIntegrationTest {
    private static final ObjectMapper JSON = new ObjectMapper();
    @ParameterizedTest
    @ValueSource(strings = {"admin", "app", "unmatched", "controller", "invalid-basis", "override"})
    void completeGoldenSchemaAndTwoRunDeterminism(String name) throws Exception {
        Path root = Path.of("src/test/resources/prefix-fixtures", name);
        Map<String, Object> first = JavaHttpAnalyzer.analyze(root, List.of("src/main/java"),
                "https://example.invalid/fixture.git", "0".repeat(40), FrameworkRules.load(root, root.resolve("rules.json")));
        Map<String, Object> second = JavaHttpAnalyzer.analyze(root, List.of("src/main/java"),
                "https://example.invalid/fixture.git", "0".repeat(40), FrameworkRules.load(root, root.resolve("rules.json")));
        byte[] expectedBytes = HistoricalGolden.currentBytes(root.resolve("expected.json"));
        JsonNode expected = JSON.readTree(expectedBytes);
        assertEquals(expected, JSON.valueToTree(HistoricalGolden.legacy(first)));
        assertArrayEquals(expectedBytes, HistoricalGolden.legacyBytes(first));
        assertArrayEquals(IndexDocument.bytes(first), IndexDocument.bytes(second));
        var schema = JsonSchemaFactory.getInstance(SpecVersion.VersionFlag.V202012)
                .getSchema(JSON.readTree(Files.readAllBytes(Path.of("../contract/traqen-index.schema.json"))));
        assertEquals(Set.of(), schema.validate(expected));
        assertEquals(Set.of(), schema.validate(JSON.valueToTree(first)));
    }
}
