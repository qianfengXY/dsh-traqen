package io.traqen.javaindex;

import com.fasterxml.jackson.databind.JsonNode;
import com.fasterxml.jackson.databind.ObjectMapper;
import com.networknt.schema.JsonSchemaFactory;
import com.networknt.schema.SpecVersion;
import java.io.IOException;
import java.nio.file.Files;
import java.nio.file.Path;
import java.util.*;
import org.junit.jupiter.api.Test;
import org.junit.jupiter.api.io.TempDir;
import static org.junit.jupiter.api.Assertions.*;

/** All snippets are source-only analyzer input; they are never compiled or executed. */
class AnonymousClassTest {
    @TempDir Path root;
    private static final ObjectMapper JSON = new ObjectMapper();
    private static final List<String> ROOTS = List.of("src/main/java");
    private static final String HEADER = """
            package demo;
            import org.springframework.web.bind.annotation.RestController;
            import org.springframework.web.bind.annotation.GetMapping;
            @RestController class Controller {
            """;
    private Path source(String source) throws Exception {
        Path file = root.resolve("src/main/java/demo/Controller.java");
        Files.createDirectories(file.getParent());
        Files.writeString(file, source);
        return file;
    }
    private JsonNode analyze(String source, FrameworkRules rules) throws Exception {
        source(source);
        var http = JavaHttpAnalyzer.analyze(root, ROOTS, "https://example.invalid/anonymous.git", "0".repeat(40), rules);
        var result = CallChainAnalyzer.analyze(root, ROOTS, List.of(), http, rules).document();
        JsonNode doc = JSON.valueToTree(result);
        var schema = JsonSchemaFactory.getInstance(SpecVersion.VersionFlag.V202012)
                .getSchema(JSON.readTree(Files.readAllBytes(Path.of("../contract/traqen-index.schema.json"))));
        assertEquals(Set.of(), schema.validate(doc), "current contract");
        Set<String> ids = new HashSet<>();
        for (JsonNode node : doc.path("nodes")) assertTrue(ids.add(node.path("id").asText()));
        for (JsonNode edge : doc.path("edges")) {
            assertTrue(ids.contains(edge.path("from").asText()));
            assertTrue(ids.contains(edge.path("to").asText()));
        }
        return doc;
    }
    private JsonNode analyze(String source) throws Exception { return analyze(source, FrameworkRules.none()); }
    private static List<JsonNode> edges(JsonNode doc, String kind) {
        List<JsonNode> result = new ArrayList<>();
        for (JsonNode edge : doc.path("edges")) if (kind.equals(edge.path("kind").asText())) result.add(edge);
        return result;
    }
    private static boolean node(JsonNode doc, String suffix) {
        for (JsonNode n : doc.path("nodes")) if (n.path("id").asText().endsWith(suffix)) return true;
        return false;
    }
    private FrameworkRules rules(String type, String method, List<String> params, String trigger, String snippet) throws Exception {
        Map<String, Object> callback = new LinkedHashMap<>();
        callback.put("id", "callback-example"); callback.put("description", "fixture callback timing declaration");
        callback.put("interfaceType", type); callback.put("method", method); callback.put("paramTypes", params); callback.put("trigger", trigger);
        callback.put("basis", List.of(Map.of("file", "src/main/java/demo/Controller.java", "startLine", 1, "endLine", 1, "snippet", snippet)));
        Path file = root.resolve("rules.json");
        Files.writeString(file, JSON.writeValueAsString(Map.of("rules", List.of(), "callbackRules", List.of(callback))));
        return FrameworkRules.load(root, file);
    }

    @Test void declarationsRegisterAndBodiesTraverseWithoutInventedSynchronousCalls() throws Exception {
        String source = HEADER + """
                @GetMapping("/run") void run() {
                    Runnable callback = new Runnable() { public void run() { downstream(); } void helper() { downstream(); } };
                }
                void downstream() {}
                }
                """;
        JsonNode doc = analyze(source);
        List<JsonNode> registrations = edges(doc, "registers");
        assertEquals(2, registrations.size());
        for (JsonNode edge : registrations) {
            assertEquals("java:demo.Controller#run()", edge.path("from").asText());
            assertEquals("certain", edge.path("certainty").asText());
            assertFalse(edge.has("trigger"));
            assertEquals(6, edge.path("evidence").path("startLine").asInt());
        }
        assertEquals(2, edges(doc, "calls").size());
        assertTrue(edges(doc, "calls").stream().allMatch(e -> e.path("from").asText().contains("$anonymous$") && e.path("to").asText().endsWith("#downstream()")));
    }

    @Test void unresolvedCallsInsideAnonymousOnlyProduceDiagnostics() throws Exception {
        JsonNode doc = analyze(HEADER + """
                @GetMapping("/run") void run() { new Runnable() { public void run() { missingReceiver.work(); missing(); } }; }
                }
                """);
        assertEquals(1, edges(doc, "registers").size());
        assertTrue(edges(doc, "calls").isEmpty());
        assertEquals(2, doc.path("diagnostics").size());
        for (JsonNode d : doc.path("diagnostics")) assertEquals("CALL_UNRESOLVED", d.path("code").asText());
        assertFalse(node(doc, "#missing()"));
    }

    @Test void nestedAndMultipleAnonymousDeclarationsHaveDistinctMethodScopedIdentities() throws Exception {
        String source = HEADER + """
                @GetMapping("/run") void run() {
                    new Runnable() { public void run() { new Runnable() { public void run() { downstream(); } }; } };
                    new Runnable() { public void run() { downstream(); } };
                }
                void downstream() {}
                }
                """;
        JsonNode first = analyze(source), second = analyze(source);
        assertEquals(first, second);
        assertEquals(3, edges(first, "registers").size());
        assertEquals(3, edges(first, "registers").stream().map(e -> e.path("to").asText()).distinct().count());
        JsonNode moved = analyze("\n\n" + source);
        assertEquals(edges(first, "registers").stream().map(e -> e.path("to").asText()).toList(),
                edges(moved, "registers").stream().map(e -> e.path("to").asText()).toList(), "line shifts do not rename anonymous identities");
        assertTrue(edges(first, "registers").stream().anyMatch(e -> e.path("from").asText().contains("$anonymous$")));
    }

    @Test void anonymousSiblingCallsUseExactSourceDeclarations() throws Exception {
        JsonNode doc = analyze(HEADER + """
                @GetMapping("/run") void run() { new Runnable() { public void run() { helper(); } void helper() { downstream(); } }; }
                void downstream() {}
                }
                """);
        assertEquals(2, edges(doc, "registers").size());
        assertEquals(2, edges(doc, "calls").size());
        assertTrue(edges(doc, "calls").stream().anyMatch(e -> e.path("from").asText().contains("$anonymous$") && e.path("to").asText().endsWith("#helper()")));
        assertFalse(node(doc, "java:demo.Controller#helper()"));
    }

    @Test void callbackRulesAreGenericSourceValidatedAndSignatureSpecific() throws Exception {
        String source = HEADER + """
                @GetMapping("/run") void run() { new Callback() { public void finished(int code) { downstream(); } public void finished() {} }; }
                void downstream() {}
                }
                interface Callback { void finished(int code); }
                """;
        source(source);
        FrameworkRules rules = rules("demo.Callback", "finished", List.of("int"), "custom_completion", "package demo;");
        JsonNode doc = analyze(source, rules);
        assertEquals(2, edges(doc, "registers").size());
        JsonNode marked = edges(doc, "registers").stream().filter(e -> e.has("trigger")).findFirst().orElseThrow();
        assertEquals("custom_completion", marked.path("trigger").asText());
        assertEquals("rule:callback-example", marked.path("rule").asText());
        assertTrue(marked.path("to").asText().endsWith("#finished(int)"));
        assertEquals(1, edges(doc, "registers").stream().filter(e -> e.has("trigger")).count());
    }

    @Test void springAfterCommitAndAfterCompletionUseConfiguredTriggers() throws Exception {
        String source = HEADER + """
                @GetMapping("/run") void run() { new org.springframework.transaction.support.TransactionSynchronization() {
                    public void afterCommit() { downstream(); } public void afterCompletion(int status) { downstream(); }
                }; }
                void downstream() {}
                }
                """;
        source(source);
        Path iface = root.resolve("src/main/java/org/springframework/transaction/support/TransactionSynchronization.java");
        Files.createDirectories(iface.getParent());
        Files.writeString(iface, "package org.springframework.transaction.support; public interface TransactionSynchronization { default void afterCommit() {} default void afterCompletion(int status) {} }");
        FrameworkRules loaded = rules("org.springframework.transaction.support.TransactionSynchronization", "afterCommit", List.of(), "transaction_after_commit", "package demo;");
        JsonNode doc = analyze(source, loaded);
        assertEquals(1, edges(doc, "registers").stream().filter(e -> "transaction_after_commit".equals(e.path("trigger").asText())).count());
        loaded = rules("org.springframework.transaction.support.TransactionSynchronization", "afterCompletion", List.of("int"), "transaction_after_completion", "package demo;");
        doc = analyze(source, loaded);
        assertEquals(1, edges(doc, "registers").stream().filter(e -> "transaction_after_completion".equals(e.path("trigger").asText())).count());
        JsonNode unconfigured = analyze(source);
        assertTrue(edges(unconfigured, "registers").stream().noneMatch(e -> e.has("trigger")), "no hardcoded Spring timing");
    }

    @Test void invalidBasisRetainsGenericRegistrationButDoesNotInferTiming() throws Exception {
        String source = HEADER + """
                @GetMapping("/run") void run() { new Callback() { public void finished() {} }; }
                }
                interface Callback { void finished(); }
                """;
        source(source);
        JsonNode doc = analyze(source, rules("demo.Callback", "finished", List.of(), "custom_completion", "not present"));
        assertEquals(1, edges(doc, "registers").size());
        assertFalse(edges(doc, "registers").get(0).has("trigger"));
        assertTrue(doc.path("diagnostics").findValuesAsText("code").contains("FRAMEWORK_RULE_BASIS_INVALID"));
    }

    @Test void sameSimpleNameAndUnresolvedInterfacesNeverReceiveTiming() throws Exception {
        String source = HEADER + """
                @GetMapping("/run") void run() { new OtherCallback() { public void finished() {} }; new Missing() { public void finished() {} }; }
                }
                interface OtherCallback { void finished(); }
                interface Callback { void finished(); }
                """;
        source(source);
        JsonNode doc = analyze(source, rules("demo.Callback", "finished", List.of(), "custom_completion", "package demo;"));
        assertEquals(2, edges(doc, "registers").size());
        assertTrue(edges(doc, "registers").stream().noneMatch(e -> e.has("trigger")));
        assertTrue(doc.path("diagnostics").findValuesAsText("code").contains("CALLBACK_TYPE_UNRESOLVED"));
    }

    @Test void nonInterfaceHelpersAndStaticInterfaceMethodsCannotAcquireTriggers() throws Exception {
        String source = HEADER + """
                @GetMapping("/run") void run() { new Callback() { public void required() {} public void unrelated() {} public void utility() {} }; }
                }
                interface Callback { void required(); static void utility() {} }
                """;
        source(source);
        for (String method : List.of("unrelated", "utility")) {
            JsonNode doc = analyze(source, rules("demo.Callback", method, List.of(), "custom_completion", "package demo;"));
            assertEquals(3, edges(doc, "registers").size());
            assertTrue(edges(doc, "registers").stream().noneMatch(e -> e.has("trigger")), method);
        }
    }

    @Test void duplicateSourceInterfacesFailClosedForTimingOnly() throws Exception {
        String source = HEADER + """
                @GetMapping("/run") void run() { new Callback() { public void finished() {} }; }
                }
                interface Callback { void finished(); }
                """;
        source(source);
        Files.writeString(root.resolve("src/main/java/demo/Duplicate.java"), "package demo; interface Callback { void finished(); }");
        JsonNode doc = analyze(source, rules("demo.Callback", "finished", List.of(), "custom_completion", "package demo;"));
        assertEquals(1, edges(doc, "registers").size());
        assertFalse(edges(doc, "registers").get(0).has("trigger"));
        assertTrue(doc.path("diagnostics").findValuesAsText("code").contains("CALLBACK_TYPE_UNRESOLVED"));
    }

    @Test void erasedOuterIdentityCollisionsNeverProduceUnresolvedRegistrations() throws Exception {
        JsonNode doc = analyze(HEADER + """
                @GetMapping("/a") void same(java.util.List<String> value) { new Runnable() { public void run() {} }; }
                @GetMapping("/b") void same(java.util.List<Integer> value) { new Runnable() { public void run() {} }; }
                }
                """);
        assertTrue(doc.path("diagnostics").findValuesAsText("code").contains("SYMBOL_ID_COLLISION"));
        assertTrue(edges(doc, "registers").isEmpty(), "do not assert certain registration from a non-unique source symbol");
    }

    @Test void anonymousFieldsAreNotMisattributedToEnclosingMethod() throws Exception {
        JsonNode doc = analyze(HEADER + """
                @GetMapping("/run") void run() { new Runnable() {
                    Runnable field = new Runnable() { public void run() { downstream(); } };
                    public void run() {}
                }; }
                void downstream() {}
                }
                """);
        assertEquals(1, edges(doc, "registers").size());
        assertFalse(node(doc, "#downstream()"));
        assertTrue(doc.path("diagnostics").findValuesAsText("code").contains("ANONYMOUS_INITIALIZER_NOT_ANALYZED"));
    }

    @Test void constructorArgumentAnonymousBodyBelongsToContainingMethodNotConstructedBody() throws Exception {
        JsonNode doc = analyze(HEADER + """
                @GetMapping("/run") void run() { new Wrapper(new Runnable() {
                    public void run() { downstream(); }
                }) { public void work() {} }; }
                void downstream() {}
                }
                class Wrapper { Wrapper(Object value) {} }
                """);
        assertEquals(2, edges(doc, "registers").size());
        assertTrue(edges(doc, "registers").stream().allMatch(e -> e.path("from").asText().equals("java:demo.Controller#run()")));
        assertTrue(node(doc, "#downstream()"));
        assertFalse(doc.path("diagnostics").findValuesAsText("code").contains("ANONYMOUS_INITIALIZER_NOT_ANALYZED"));
    }

    @Test void badTriggerOrUnsafeBasisFailsClosed() throws Exception {
        source(HEADER + "}");
        assertThrows(IOException.class, () -> rules("demo.Callback", "finished", List.of(), "bad trigger", "package demo;"));
        assertThrows(IOException.class, () -> rules("Callback", "finished", List.of(), "finished", "package demo;"));
    }

    @Test void lambdasRetainTheirExistingInlineTreatmentWithoutNewRegistration() throws Exception {
        JsonNode doc = analyze(HEADER + """
                @GetMapping("/run") void run() { Runnable lambda = () -> downstream(); }
                void downstream() {}
                }
                """);
        assertTrue(edges(doc, "registers").isEmpty());
        assertEquals(1, edges(doc, "calls").size());
        assertTrue(node(doc, "#downstream()"));
    }
}
