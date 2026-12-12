package io.traqen.javaindex;

import com.fasterxml.jackson.databind.JsonNode;
import com.fasterxml.jackson.databind.ObjectMapper;
import java.nio.file.Files;
import java.nio.file.Path;
import java.util.List;
import org.junit.jupiter.api.Test;
import static org.junit.jupiter.api.Assertions.*;

/** Parses synthetic sources only; never executes the sample program. */
class GenericOverloadBoundsTest {
    private JsonNode analyze(boolean reverse, String argument) throws Exception {
        Path scratch = Path.of("../.toolchain/tmp").toAbsolutePath().normalize();
        Files.createDirectories(scratch);
        Path root = Files.createTempDirectory(scratch, "generic-overloads-");
        Path source = root.resolve("src/main/java/demo/Controller.java");
        Files.createDirectories(source.getParent());
        String channel = "public <T extends Channel> void send(T message) {}";
        String stream = "public <T extends Stream> void send(T message) {}";
        String types = argument.equals("both")
                ? "interface Channel {} interface Stream {} class ChildChannel implements Channel {} class Both implements Channel, Stream {}"
                : "class Channel {} class Stream {} class ChildChannel extends Channel {} class Both extends Channel {}";
        Files.writeString(source, "package demo;\n" + types + "\n" + """
                class Bus {
                """ + (reverse ? stream + channel : channel + stream) + """
                }
                @org.springframework.web.bind.annotation.RestController
                public class Controller {
                  Bus bus;
                  @org.springframework.web.bind.annotation.GetMapping("/send")
                  public void run(Channel channel, Stream stream, ChildChannel child, Both both) {
                """ + "bus.send(" + argument + ");\n}}\n");
        var roots = List.of("src/main/java");
        var result = CallChainAnalyzer.analyze(root, roots, List.of(),
                JavaHttpAnalyzer.analyze(root, roots, "https://example.invalid/fixture.git", "0".repeat(40)));
        return new ObjectMapper().valueToTree(HistoricalGolden.legacy(result.document()));
    }
    private List<String> targets(JsonNode graph) {
        var result = new java.util.ArrayList<String>();
        for (JsonNode edge : graph.path("edges"))
            if (edge.path("kind").asText().equals("calls") && edge.path("from").asText().contains("Controller#run"))
                result.add(edge.path("to").asText());
        return result;
    }
    @Test void unrelatedBoundsChooseActualTypeRegardlessOfDeclarationOrder() throws Exception {
        for (boolean reverse : List.of(false, true)) {
            assertEquals(List.of("java:demo.Bus#send(demo.Channel)"), targets(analyze(reverse, "channel")));
            assertEquals(List.of("java:demo.Bus#send(demo.Stream)"), targets(analyze(reverse, "stream")));
            assertEquals(List.of("java:demo.Bus#send(demo.Channel)"), targets(analyze(reverse, "child")));
        }
    }
    @Test void multipleApplicableBoundsProduceAnExplicitAmbiguityReason() throws Exception {
        for (boolean reverse : List.of(false, true)) {
            JsonNode graph = analyze(reverse, "both");
            assertTrue(targets(graph).isEmpty());
            assertTrue(graph.path("diagnostics").toString().contains("AMBIGUOUS_CALL"));
        }
    }
    @Test void nullAmbiguityNeverBecomesAnArbitraryCallEdge() throws Exception {
        for (boolean reverse : List.of(false, true)) {
            JsonNode graph = analyze(reverse, "null");
            assertTrue(targets(graph).isEmpty());
            assertTrue(graph.path("diagnostics").toString().contains("CALL_UNRESOLVED"));
        }
    }
}
