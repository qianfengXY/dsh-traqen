package io.traqen.javaindex;

import com.fasterxml.jackson.databind.ObjectMapper;
import java.io.IOException;
import java.nio.charset.StandardCharsets;
import java.nio.file.Files;
import java.nio.file.Path;
import java.util.ArrayList;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;
import java.util.Set;
import java.util.stream.Stream;
import org.junit.jupiter.api.Test;
import org.junit.jupiter.params.ParameterizedTest;
import org.junit.jupiter.params.provider.Arguments;
import org.junit.jupiter.params.provider.MethodSource;
import static org.junit.jupiter.api.Assertions.*;

/** Synthetic repositories only; every test write stays under analyzer-java/target/tmp. */
class FrameworkRulesTest {
    private static final ObjectMapper JSON = new ObjectMapper();
    private static final String REST = "org.springframework.web.bind.annotation.RestController";
    private static final String SOURCE = "module/src/main/java/example/WebConfig.java";
    private static final String CONFIG = "server/src/main/resources/application.yaml";
    private static final String ADMIN = "example.controller.admin.wallet";
    private static final String APP = "example.controller.app.wallet";

    private record Fixture(Path temporary, Path root, Path ruleFile) {
        Path write(String name, String text) throws IOException {
            Path path = root.resolve(name);
            assertTrue(path.toAbsolutePath().normalize().startsWith(root));
            Files.createDirectories(path.getParent());
            Files.writeString(path, text, StandardCharsets.UTF_8);
            return path;
        }
        FrameworkRules load(List<Map<String, Object>> rules) throws IOException {
            Files.writeString(ruleFile, JSON.writeValueAsString(Map.of("rules", rules)), StandardCharsets.UTF_8);
            return FrameworkRules.load(root, ruleFile);
        }
    }

    private static Fixture fixture() throws IOException {
        Path module = Path.of("").toAbsolutePath().normalize();
        Path temporaryRoot = module.resolve("target/tmp");
        Files.createDirectories(temporaryRoot);
        Path temporary = Files.createTempDirectory(temporaryRoot, "framework-rules-");
        Path root = temporary.resolve("repo");
        Files.createDirectories(root);
        Fixture fixture = new Fixture(temporary, root, temporary.resolve("rules.json"));
        fixture.write(SOURCE, "package example;\n// prefix mechanics\nclass WebConfig {}\n");
        fixture.write(CONFIG, "# no deployment overrides\nserver:\n  port: 8080\n");
        return fixture;
    }

    private static Map<String, Object> rule(String id, String group) {
        Map<String, Object> rule = new LinkedHashMap<>();
        rule.put("id", id);
        rule.put("description", "Source-validated " + group + " API prefix");
        rule.put("prefix", "/" + group + "-api");
        rule.put("annotation", REST);
        rule.put("packagePattern", "**.controller." + group + ".**");
        rule.put("basis", List.of(basis(SOURCE, 2, 2, "prefix mechanics")));
        rule.put("overrideKeys", List.of("yudao.web." + group + "-api.prefix", "yudao.web." + group + "-api.controller", "yudao.web." + group + "-api"));
        rule.put("configFiles", List.of(CONFIG));
        return rule;
    }

    private static Map<String, Object> basis(String file, int start, int end, String snippet) {
        return Map.of("file", file, "startLine", start, "endLine", end, "snippet", snippet);
    }

    private static FrameworkRules.Decision apply(FrameworkRules rules, String packageName) {
        return rules.apply(packageName, Set.of(REST), "/wallet/get", true);
    }

    private static void assertInvalid(FrameworkRules rules, String code) {
        FrameworkRules.Decision decision = apply(rules, ADMIN);
        assertEquals("/wallet/get", decision.path());
        assertFalse(decision.resolved());
        assertTrue(decision.applicable());
        assertFalse(decision.valid());
        assertEquals(List.of("admin"), decision.ruleIds());
        assertTrue(rules.diagnostics().stream().anyMatch(d -> d.get("code").equals(code)), rules.diagnostics().toString());
        assertEquals(false, rules.nodes().get(0).get("valid"));
    }

    @Test
    void independentlyHitsBothRulesAndNormalizesOnlyApplicableResolvedPaths() throws IOException {
        Fixture fixture = fixture();
        FrameworkRules rules = fixture.load(List.of(rule("app", "app"), rule("admin", "admin")));
        assertEquals(new FrameworkRules.Decision("/admin-api/wallet/get", true, true, true, List.of("admin")), apply(rules, ADMIN));
        assertEquals(new FrameworkRules.Decision("/app-api/wallet/get", true, true, true, List.of("app")), apply(rules, APP));
        assertTrue(rules.diagnostics().isEmpty());
        assertEquals(List.of("rule:admin", "rule:app"), rules.nodes().stream().map(n -> n.get("id")).toList());
        Map<String, Object> definition = rule("admin", "admin");
        definition.put("prefix", "//admin-api///");
        FrameworkRules normalized = fixture.load(List.of(definition));
        assertEquals("/admin-api/wallet/get", normalized.apply(ADMIN, Set.of(REST), "//wallet///get//", true).path());
    }

    @Test
    void noMatchingPackageOrAnnotationDoesNotNormalizeOrChangeCertainty() throws IOException {
        FrameworkRules rules = fixture().load(List.of(rule("admin", "admin")));
        for (Set<String> annotations : List.of(Set.of("org.springframework.stereotype.Controller"), Set.of("foreign.RestController"), Set.of("RestController"), Set.<String>of())) {
            assertEquals(new FrameworkRules.Decision("//raw//", true, false, true, List.of()),
                    rules.apply(ADMIN, annotations, "//raw//", true));
        }
        assertEquals(new FrameworkRules.Decision("${path}", false, false, true, List.of()),
                rules.apply("example.controller.other", Set.of(REST), "${path}", false));
        assertEquals(new FrameworkRules.Decision("//raw//", true, false, true, List.of()),
                FrameworkRules.none().apply(ADMIN, Set.of(REST), "//raw//", true));
        assertTrue(FrameworkRules.none().nodes().isEmpty());
        assertTrue(FrameworkRules.none().diagnostics().isEmpty());
    }

    @Test
    void unresolvedDeclarationsAreNotPrefixedButRetainApplicableRuleIds() throws IOException {
        FrameworkRules rules = fixture().load(List.of(rule("admin", "admin")));
        assertEquals(new FrameworkRules.Decision("PATH + \"/x\"", false, true, true, List.of("admin")),
                rules.apply(ADMIN, Set.of(REST), "PATH + \"/x\"", false));
    }

    @Test
    void allBasisRangesMustContainExactTextAndMissingEvidenceOnlyInvalidatesItsRule() throws IOException {
        Fixture fixture = fixture();
        Map<String, Object> admin = rule("admin", "admin");
        admin.put("basis", List.of(basis(SOURCE, 2, 2, "prefix mechanics"), basis(SOURCE, 3, 3, "missing proof")));
        FrameworkRules rules = fixture.load(List.of(admin, rule("app", "app")));
        assertInvalid(rules, "FRAMEWORK_RULE_BASIS_INVALID");
        assertEquals("/app-api/wallet/get", apply(rules, APP).path());
        assertEquals(Map.of("file", SOURCE, "startLine", 3, "endLine", 3), rules.diagnostics().get(0).get("evidence"));
        for (Map<String, Object> invalid : List.of(basis(SOURCE, 1, 1, "prefix mechanics"), basis(SOURCE, 2, 9, "prefix mechanics"),
                basis("module/src/main/java/example/Missing.java", 1, 1, "prefix mechanics"))) {
            admin.put("basis", List.of(invalid));
            assertInvalid(fixture.load(List.of(admin)), "FRAMEWORK_RULE_BASIS_INVALID");
        }
    }

    @Test
    void checksSourceAgainForEveryLoadAndHandlesCrLfRanges() throws IOException {
        Fixture fixture = fixture();
        fixture.write(SOURCE, "package example;\r\n// prefix mechanics\r\nclass WebConfig {}\r\n");
        assertTrue(apply(fixture.load(List.of(rule("admin", "admin"))), ADMIN).valid());
        fixture.write(SOURCE, "package example;\n// changed framework\nclass WebConfig {}\n");
        assertInvalid(fixture.load(List.of(rule("admin", "admin"))), "FRAMEWORK_RULE_BASIS_INVALID");
    }

    static Stream<Arguments> yamlOverrides() {
        return Stream.of(
                Arguments.of("yudao:\n  web:\n    admin-api:\n      prefix: /changed\n", "FRAMEWORK_RULE_CONFIG_OVERRIDE"),
                Arguments.of("yudao.web.admin-api.prefix: /changed\n", "FRAMEWORK_RULE_CONFIG_OVERRIDE"),
                Arguments.of("'yudao.web.admin-api.prefix': ''\n", "FRAMEWORK_RULE_CONFIG_OVERRIDE"),
                Arguments.of("\"yudao.web.admin-api.controller\": '**.different.**'\n", "FRAMEWORK_RULE_CONFIG_OVERRIDE"),
                Arguments.of("yudao.web:\n  adminApi:\n    controller: '**.different.**'\n", "FRAMEWORK_RULE_CONFIG_OVERRIDE"),
                Arguments.of("yudao.web.admin_api.prefix: null\n", "FRAMEWORK_RULE_CONFIG_OVERRIDE"),
                Arguments.of("yudao.web.admin-api: null\n", "FRAMEWORK_RULE_CONFIG_OVERRIDE"),
                Arguments.of("yudao.web: ~\n", "FRAMEWORK_RULE_CONFIG_OVERRIDE"),
                Arguments.of("yudao.web.admin-api:\n  - /changed\n", "FRAMEWORK_RULE_CONFIG_OVERRIDE"),
                Arguments.of("yudao.web.admin-api: {prefix: /changed}\n", "FRAMEWORK_RULE_CONFIG_UNSUPPORTED"),
                Arguments.of("yudao: {web: {admin-api: {prefix: /changed}}}\n", "FRAMEWORK_RULE_CONFIG_UNSUPPORTED"),
                Arguments.of("defaults: &settings\n  prefix: /changed\nyudao.web.admin-api: *settings\n", "FRAMEWORK_RULE_CONFIG_UNSUPPORTED"),
                Arguments.of("defaults:\n  prefix: /changed\nyudao.web.admin-api:\n  <<: *settings\n", "FRAMEWORK_RULE_CONFIG_UNSUPPORTED"),
                Arguments.of("yudao.web.admin-api.prefix: !!str /changed\n", "FRAMEWORK_RULE_CONFIG_UNSUPPORTED"),
                Arguments.of("other: value\n---\nyudao.web.admin-api.prefix: /changed\n", "FRAMEWORK_RULE_CONFIG_OVERRIDE"),
                Arguments.of("\uFEFFyudao.web.admin-api.prefix: /changed\n", "FRAMEWORK_RULE_CONFIG_OVERRIDE"));
    }

    @ParameterizedTest
    @MethodSource("yamlOverrides")
    void detectsYamlOverridesOrFailsClosedWithoutInterpretingValues(String yaml, String code) throws IOException {
        Fixture fixture = fixture();
        fixture.write(CONFIG, yaml);
        FrameworkRules rules = fixture.load(List.of(rule("admin", "admin")));
        assertInvalid(rules, code);
    }

    @Test
    void scalarAncestorReplacementIsCaughtEvenWithoutExplicitParentOverrideKey() throws IOException {
        Fixture fixture = fixture();
        fixture.write(CONFIG, "yudao.web.admin-api: null\n");
        Map<String, Object> definition = rule("admin", "admin");
        definition.put("overrideKeys", List.of("yudao.web.admin-api.prefix"));
        assertInvalid(fixture.load(List.of(definition)), "FRAMEWORK_RULE_CONFIG_OVERRIDE");
    }

    @Test
    void emptyYamlAncestorWithoutChildrenIsNullIncludingCommentsBlanksAndDocumentEnds() throws IOException {
        Fixture fixture = fixture();
        Map<String, Object> definition = rule("admin", "admin");
        definition.put("overrideKeys", List.of("yudao.web.admin-api.prefix"));
        for (String yaml : List.of("yudao.web.admin-api:\n", "yudao.web.admin-api: # empty\n\n  # no child\n",
                "yudao.web.admin-api:\n---\nother: true\n", "yudao:\n  web:\n")) {
            fixture.write(CONFIG, yaml);
            assertInvalid(fixture.load(List.of(definition)), "FRAMEWORK_RULE_CONFIG_OVERRIDE");
        }
    }

    @Test
    void commentsQuotedValuesBlockScalarsAndUnrelatedSequencesAreNotConfigurationKeys() throws IOException {
        Fixture fixture = fixture();
        fixture.write(CONFIG, """
                # yudao.web.admin-api.prefix: /commented
                text: "yudao.web.admin-api.prefix: /not-a-key # quoted"
                folded: >-
                  yudao.web.admin-api.prefix: /not-a-key
                  yudao:
                    web:
                      admin-api:
                        prefix: /not-a-key
                literal: |2+
                  yudao.web.admin-api.controller: '**.fake.**'
                unrelated:
                  values:
                    - yudao.web.admin-api.prefix
                    - 'another # quoted string'
                yudao:
                  web:
                    admin-ui:
                      url: https://example.invalid/#anchor # not an API override
                --- # multi-document boundary resets nesting
                other: true # yudao.web.admin-api.prefix: /comment
                """);
        FrameworkRules rules = fixture.load(List.of(rule("admin", "admin")));
        assertTrue(apply(rules, ADMIN).valid(), rules.diagnostics().toString());
        assertTrue(rules.diagnostics().isEmpty());
    }

    static Stream<String> propertiesOverrides() {
        return Stream.of("yudao.web.admin-api.prefix=/changed\n", "yudao.web.admin-api.controller : **.other.**\n",
                "yudao.web.admin-api.prefix\n", "yudao.web.adminApi.prefix = /changed\n",
                "yudao.web.admin-api.pre\\\n    fix=/changed\n", "yudao.web.admin-api.pr\\u0065fix=/changed\n",
                "\uFEFFyudao.web.admin-api.prefix=/changed\n", "yudao.web.admin-api=null\n");
    }

    @ParameterizedTest
    @MethodSource("propertiesOverrides")
    void detectsPropertiesOverridesIncludingEscapesAndContinuations(String properties) throws IOException {
        Fixture fixture = fixture();
        String file = "server/src/main/resources/application.properties";
        fixture.write(file, properties);
        Map<String, Object> definition = rule("admin", "admin");
        definition.put("configFiles", List.of(file));
        assertInvalid(fixture.load(List.of(definition)), "FRAMEWORK_RULE_CONFIG_OVERRIDE");
    }

    @Test
    void propertiesCommentsAndValuesAreNotKeysAndMalformedUnicodeFailsClosed() throws IOException {
        Fixture fixture = fixture();
        String file = "server/src/main/resources/application.properties";
        fixture.write(file, " # yudao.web.admin-api.prefix=/comment\n!yudao.web.admin-api.controller=comment\n"
                + "text=yudao.web.admin-api.prefix\ncontinuation=some value\\\n yudao.web.admin-api.prefix=/still-value\n");
        Map<String, Object> definition = rule("admin", "admin");
        definition.put("configFiles", List.of(file));
        assertTrue(apply(fixture.load(List.of(definition)), ADMIN).valid());
        fixture.write(file, "bad=\\uXXXX\n");
        assertInvalid(fixture.load(List.of(definition)), "FRAMEWORK_RULE_CONFIG_UNREADABLE");
    }

    @Test
    void explicitFileListIsNotExpandedAndMissingListedFilesFailClosed() throws IOException {
        Fixture fixture = fixture();
        fixture.write("server/src/main/resources/unlisted.yaml", "yudao.web.admin-api.prefix: /ignored\n");
        assertTrue(apply(fixture.load(List.of(rule("admin", "admin"))), ADMIN).valid());
        Map<String, Object> definition = rule("admin", "admin");
        definition.put("configFiles", List.of("server/src/main/resources/missing.yaml"));
        assertInvalid(fixture.load(List.of(definition)), "FRAMEWORK_RULE_CONFIG_UNREADABLE");
        fixture.write(CONFIG, "");
        assertTrue(apply(fixture.load(List.of(rule("admin", "admin"))), ADMIN).valid());
    }

    @Test
    void onlyMainJavaMayProvideBasisAndNeitherTargetNorClassesMayBeRead() throws IOException {
        Fixture fixture = fixture();
        for (String file : List.of("module/src/test/java/Test.java", "module/target/src/main/java/Generated.java", "module/src/main/java/X.class", "module/src/main/java/classes/Generated.java")) {
            fixture.write(file, "prefix mechanics\n");
            Map<String, Object> definition = rule("admin", "admin");
            definition.put("basis", List.of(basis(file, 1, 1, "prefix mechanics")));
            assertInvalid(fixture.load(List.of(definition)), "FRAMEWORK_RULE_BASIS_INVALID");
        }
        for (String file : List.of("server/target/application.yaml", "server/classes/application.properties", "server/application.txt", "server/X.class")) {
            fixture.write(file, "# no overrides\n");
            Map<String, Object> definition = rule("admin", "admin");
            definition.put("configFiles", List.of(file));
            assertInvalid(fixture.load(List.of(definition)), "FRAMEWORK_RULE_CONFIG_UNREADABLE");
        }
    }

    @Test
    void symlinkFilesDirectoriesRootsAndRuleFilesAreNeverFollowed() throws IOException {
        Fixture fixture = fixture();
        Path actual = fixture.write("actual/src/main/java/Basis.java", "prefix mechanics\n");
        Path alias = fixture.root.resolve("module/src/main/java/Alias.java");
        Files.createSymbolicLink(alias, actual);
        Map<String, Object> definition = rule("admin", "admin");
        definition.put("basis", List.of(basis("module/src/main/java/Alias.java", 1, 1, "prefix mechanics")));
        assertInvalid(fixture.load(List.of(definition)), "FRAMEWORK_RULE_BASIS_INVALID");
        Path parentAlias = fixture.root.resolve("linked");
        Files.createSymbolicLink(parentAlias, fixture.root.resolve("actual"));
        definition.put("basis", List.of(basis("linked/src/main/java/Basis.java", 1, 1, "prefix mechanics")));
        assertInvalid(fixture.load(List.of(definition)), "FRAMEWORK_RULE_BASIS_INVALID");
        Path configAlias = fixture.root.resolve("server/src/main/resources/alias.yaml");
        Files.createSymbolicLink(configAlias, fixture.root.resolve(CONFIG));
        definition = rule("admin", "admin");
        definition.put("configFiles", List.of("server/src/main/resources/alias.yaml"));
        assertInvalid(fixture.load(List.of(definition)), "FRAMEWORK_RULE_CONFIG_UNREADABLE");
        Path rootAlias = fixture.temporary.resolve("repo-alias");
        Files.createSymbolicLink(rootAlias, fixture.root);
        assertThrows(IOException.class, () -> FrameworkRules.load(rootAlias, fixture.ruleFile));
        Path ruleAlias = fixture.temporary.resolve("rules-alias.json");
        Files.createSymbolicLink(ruleAlias, fixture.ruleFile);
        assertThrows(IOException.class, () -> FrameworkRules.load(fixture.root, ruleAlias));
    }

    @Test
    void outOfRepositoryAndNonCanonicalReferencesAreRejectedAsMalformedBeforeReading() throws IOException {
        Fixture fixture = fixture();
        for (String invalid : List.of("../outside.yaml", "/outside.yaml", "C:/outside.yaml", "server//config.yaml", "server/./config.yaml", "server/../config.yaml", "server\\config.yaml")) {
            Map<String, Object> definition = rule("admin", "admin");
            definition.put("configFiles", List.of(invalid));
            assertThrows(IOException.class, () -> fixture.load(List.of(definition)), invalid);
        }
        Map<String, Object> definition = rule("admin", "admin");
        definition.put("basis", List.of(basis("../outside.java", 1, 1, "proof")));
        assertThrows(IOException.class, () -> fixture.load(List.of(definition)));
    }

    @Test
    void multipleMatchesNeverInferPriorityAndReportOneStableDiagnostic() throws IOException {
        Fixture fixture = fixture();
        Map<String, Object> second = rule("another", "admin");
        second.put("prefix", "/another");
        FrameworkRules rules = fixture.load(List.of(second, rule("admin", "admin")));
        assertEquals(new FrameworkRules.Decision("/wallet/get", false, true, false, List.of("admin", "another")), apply(rules, ADMIN));
        apply(rules, ADMIN);
        assertEquals(1, rules.diagnostics().size());
        assertEquals("FRAMEWORK_RULE_AMBIGUOUS", rules.diagnostics().get(0).get("code"));
    }

    @Test
    void nodesExposeAllBasisAndImmutableIdListsWithoutInventedMetadata() throws IOException {
        Fixture fixture = fixture();
        Map<String, Object> definition = rule("admin", "admin");
        definition.put("basis", List.of(basis(SOURCE, 2, 2, "prefix mechanics"), basis(SOURCE, 3, 3, "WebConfig")));
        FrameworkRules rules = fixture.load(List.of(definition));
        Map<String, Object> node = rules.nodes().get(0);
        assertEquals(Set.of("id", "kind", "description", "evidence", "basis", "valid"), node.keySet());
        assertEquals(Map.of("file", SOURCE, "startLine", 2, "endLine", 2), node.get("evidence"));
        assertEquals(definition.get("basis"), node.get("basis"));
        assertThrows(UnsupportedOperationException.class, () -> node.put("valid", false));
        assertThrows(UnsupportedOperationException.class, () -> apply(rules, ADMIN).ruleIds().add("other"));
    }

    @Test
    void malformedRuleDocumentsAreRejectedInsteadOfPartiallyApplied() throws IOException {
        Fixture fixture = fixture();
        Map<String, Object> duplicate = rule("admin", "admin");
        assertThrows(IOException.class, () -> fixture.load(List.of(duplicate, duplicate)));
        for (String field : List.of("basis", "annotation", "configFiles")) {
            Map<String, Object> missing = rule("admin", "admin");
            missing.remove(field);
            assertThrows(IOException.class, () -> fixture.load(List.of(missing)));
        }
        Map<String, Object> empty = rule("admin", "admin");
        empty.put("basis", List.of());
        assertThrows(IOException.class, () -> fixture.load(List.of(empty)));
        Map<String, Object> emptyConfigs = rule("admin", "admin");
        emptyConfigs.put("configFiles", List.of());
        assertThrows(IOException.class, () -> fixture.load(List.of(emptyConfigs)));
        for (Map<String, Object> invalid : List.<Map<String, Object>>of(Map.of("startLine", 0), Map.of("endLine", 1), Map.of("unknown", "field"))) {
            Map<String, Object> invalidBasis = new LinkedHashMap<>(basis(SOURCE, 2, 2, "prefix mechanics"));
            invalidBasis.putAll(invalid);
            Map<String, Object> bad = rule("admin", "admin");
            bad.put("basis", List.of(invalidBasis));
            assertThrows(IOException.class, () -> fixture.load(List.of(bad)));
        }
        Map<String, Object> template = rule("admin", "admin");
        template.put("packagePattern", "**.{controller}.admin.**");
        assertThrows(IOException.class, () -> fixture.load(List.of(template)));
        for (String invalid : List.of("{\"rules\":[],\"rules\":[]}", "{\"rules\":[]} {}", "{\"rules\":null}", "{\"rules\":[],\"extra\":true}")) {
            Files.writeString(fixture.ruleFile, invalid, StandardCharsets.UTF_8);
            assertThrows(IOException.class, () -> FrameworkRules.load(fixture.root, fixture.ruleFile));
        }
    }

    @Test
    void repeatedLoadsAndRuleOrderHaveIdenticalReadOnlyOutputWithoutHostPaths() throws IOException {
        Fixture fixture = fixture();
        fixture.write(CONFIG, "yudao.web.admin-api.prefix: /overridden\n");
        List<Map<String, Object>> definitions = new ArrayList<>(List.of(rule("app", "app"), rule("admin", "admin")));
        FrameworkRules first = fixture.load(definitions);
        java.util.Collections.reverse(definitions);
        FrameworkRules second = fixture.load(definitions);
        assertEquals(JSON.writeValueAsString(first.nodes()), JSON.writeValueAsString(second.nodes()));
        assertEquals(JSON.writeValueAsString(first.diagnostics()), JSON.writeValueAsString(second.diagnostics()));
        assertFalse(JSON.writeValueAsString(first.diagnostics()).contains(fixture.root.toString()));
        assertEquals("yudao.web.admin-api.prefix: /overridden\n", Files.readString(fixture.root.resolve(CONFIG)));
    }
}
