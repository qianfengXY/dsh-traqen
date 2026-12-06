package io.traqen.javaindex;

import com.fasterxml.jackson.databind.ObjectMapper;
import com.networknt.schema.JsonSchemaFactory;
import com.networknt.schema.SpecVersion;
import java.nio.file.Files;
import java.nio.file.Path;
import java.util.List;
import java.util.Map;
import java.util.Set;
import org.junit.jupiter.params.ParameterizedTest;
import org.junit.jupiter.params.provider.ValueSource;
import static org.junit.jupiter.api.Assertions.*;

/** Hand-authored complete goldens for retroactive ambiguity and heterogeneous route merging. */
class PrefixConflictTest {
    private static final ObjectMapper JSON = new ObjectMapper();

    @ParameterizedTest
    @ValueSource(strings = {"symbol-collision", "heterogeneous-path"})
    void completeGoldenSchemaAndDeterministicBytes(String name) throws Exception {
        Path root = Path.of("src/test/resources/prefix-conflict-fixtures", name);
        byte[] expected = HistoricalGolden.currentBytes(root.resolve("expected.json"));
        Map<String, Object> first = analyze(root);
        byte[] actual = IndexDocument.bytes(first);
        assertArrayEquals(expected, HistoricalGolden.legacyBytes(actual), "Legacy independent golden, including object key order and LF");
        assertArrayEquals(actual, IndexDocument.bytes(analyze(root)), "Two fresh invocations");
        var schema = JsonSchemaFactory.getInstance(SpecVersion.VersionFlag.V202012)
                .getSchema(JSON.readTree(Files.readAllBytes(Path.of("../contract/traqen-index.schema.json"))));
        assertEquals(Set.of(), schema.validate(JSON.readTree(expected)));
        assertEquals(Set.of(), schema.validate(JSON.valueToTree(first)));
    }

    private static Map<String, Object> analyze(Path root) throws Exception {
        return JavaHttpAnalyzer.analyze(root, List.of("src/main/java"),
                "https://example.invalid/fixture.git", "0".repeat(40),
                FrameworkRules.load(root, root.resolve("rules.json")));
    }
}
