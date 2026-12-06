package io.traqen.javaindex;

import com.fasterxml.jackson.databind.ObjectMapper;
import com.github.javaparser.JavaParser;
import com.github.javaparser.ParserConfiguration;
import com.github.javaparser.ast.body.TypeDeclaration;
import com.github.javaparser.symbolsolver.JavaSymbolSolver;
import com.github.javaparser.symbolsolver.resolution.typesolvers.CombinedTypeSolver;
import com.github.javaparser.symbolsolver.resolution.typesolvers.JavaParserTypeSolver;
import com.github.javaparser.symbolsolver.resolution.typesolvers.ReflectionTypeSolver;
import java.io.IOException;
import java.nio.file.Files;
import java.nio.file.Path;
import java.util.*;
import org.junit.jupiter.api.Test;
import static org.junit.jupiter.api.Assertions.*;

/** Isolated synthetic repositories: neither corpus code nor fixture classes are compiled/run. */
class JobEntrypointsTest {
    private static final ObjectMapper JSON = new ObjectMapper();
    private static final String HANDLER = "support/src/main/java/fixture/JobHandler.java";
    private static final List<String> SCANS = List.of("jobs/src/main/java");
    private static final String COMPONENT = "fixture.Component";

    private record Fixture(Path root, Path ruleFile) {
        Path write(String file, String source) throws IOException {
            Path path = root.resolve(file);
            assertTrue(path.toAbsolutePath().normalize().startsWith(root));
            Files.createDirectories(path.getParent());
            Files.writeString(path, source);
            return path;
        }
        void job(String name, String source) throws IOException { write("jobs/src/main/java/fixture/" + name + ".java", source); }
        FrameworkRules load(Map<String, Object> rule) throws IOException {
            Files.writeString(ruleFile, JSON.writeValueAsString(Map.of("rules", List.of(), "jobRules", List.of(rule))));
            return FrameworkRules.load(root, ruleFile);
        }
        Map<String, TypeDeclaration<?>> sources() throws IOException {
            CombinedTypeSolver solver = new CombinedTypeSolver(new ReflectionTypeSolver(),
                    new JavaParserTypeSolver(root.resolve("support/src/main/java")),
                    new JavaParserTypeSolver(root.resolve("jobs/src/main/java")));
            JavaParser parser = new JavaParser(new ParserConfiguration().setSymbolResolver(new JavaSymbolSolver(solver)));
            Map<String, TypeDeclaration<?>> sources = new TreeMap<>();
            for (String sourceRoot : List.of("support/src/main/java", "jobs/src/main/java")) {
                try (var paths = Files.walk(root.resolve(sourceRoot))) {
                    for (Path path : paths.filter(p -> p.toString().endsWith(".java")).sorted().toList()) {
                        var unit = parser.parse(path).getResult().orElseThrow();
                        for (TypeDeclaration<?> type : unit.findAll(TypeDeclaration.class))
                            type.getFullyQualifiedName().ifPresent(name -> sources.put(name, type));
                    }
                }
            }
            return sources;
        }
        Map<String, Object> discover() throws IOException { return discover(load(rule()), Set.of()); }
        Map<String, Object> discover(FrameworkRules rules, Set<String> duplicates) throws IOException {
            return JobEntrypoints.discover(input(), SCANS, sources(), duplicates, rules);
        }
    }

    private static Fixture fixture() throws IOException {
        Path temporary = Path.of("target/tmp").toAbsolutePath().normalize();
        Files.createDirectories(temporary);
        Path directory = Files.createTempDirectory(temporary, "job-rules-");
        Path root = directory.resolve("repo");
        Files.createDirectories(root.resolve("jobs/src/main/java"));
        Fixture fixture = new Fixture(root, directory.resolve("rules.json"));
        fixture.write(HANDLER, "package fixture;\npublic interface JobHandler { String execute(String param); }\n");
        fixture.write("support/src/main/java/fixture/Component.java",
                "package fixture;\npublic @interface Component { String value() default \"\"; }\n");
        return fixture;
    }

    private static Map<String, Object> rule() {
        Map<String, Object> rule = new LinkedHashMap<>();
        rule.put("id", "fixture-job");
        rule.put("description", "Synthetic source job contract");
        rule.put("handlerInterface", "fixture.JobHandler");
        rule.put("entryMethod", "execute");
        rule.put("paramTypes", List.of("java.lang.String"));
        rule.put("componentAnnotation", COMPONENT);
        rule.put("beanNameRule", "lowercase_first_character");
        rule.put("basis", List.of(Map.of("file", HANDLER, "startLine", 2, "endLine", 2, "snippet", "String execute(String param);")));
        return rule;
    }
    private static Map<String, Object> input() {
        return IndexDocument.document("https://example.invalid/jobs.git", "0".repeat(40), SCANS,
                new ArrayList<>(), new ArrayList<>(), new ArrayList<>());
    }
    @SuppressWarnings("unchecked")
    private static List<Map<String, Object>> values(Map<String, Object> result, String field) {
        return (List<Map<String, Object>>) result.get(field);
    }
    private static Map<String, Object> node(Map<String, Object> result, String id) {
        return values(result, "nodes").stream().filter(n -> id.equals(n.get("id"))).findFirst().orElseThrow();
    }
    private static Set<String> ids(Map<String, Object> result) {
        Set<String> ids = new TreeSet<>();
        values(result, "nodes").forEach(n -> ids.add(n.get("id").toString()));
        return ids;
    }
    private static boolean diagnostic(Map<String, Object> result, String code) {
        return values(result, "diagnostics").stream().anyMatch(d -> code.equals(d.get("code")));
    }
    private static List<Map<String, Object>> jobs(Map<String, Object> result) {
        return values(result, "nodes").stream().filter(n -> "job".equals(n.get("protocol"))).toList();
    }
    private static void noCertainJob(Map<String, Object> result) {
        assertTrue(jobs(result).stream().noneMatch(n -> "certain".equals(n.get("certainty"))));
        assertTrue(values(result, "edges").stream().noneMatch(e -> "certain".equals(e.get("certainty"))));
    }

    @Test
    void explicitImportedAnnotationWithoutLibraryJarHasPositiveSourceIdentity() throws Exception {
        Fixture f = fixture();
        f.job("SourceOnlyJob", "package fixture; import org.example.JobComponent; @JobComponent public class SourceOnlyJob implements JobHandler { public String execute(String param) { return param; } }");
        Map<String, Object> sourceRule = rule();
        sourceRule.put("componentAnnotation", "org.example.JobComponent");
        Map<String, Object> result = f.discover(f.load(sourceRule), Set.of());
        assertEquals(1, jobs(result).size());
        assertEquals("certain", jobs(result).get(0).get("certainty"));
        assertTrue(ids(result).contains("job:sourceOnlyJob"));

        Fixture shadowed = fixture();
        shadowed.job("JobComponent", "package fixture; public @interface JobComponent {}");
        shadowed.job("LocalJob", "package fixture; import org.example.*; @JobComponent public class LocalJob implements JobHandler { public String execute(String param) { return param; } }");
        Map<String, Object> rejected = shadowed.discover(shadowed.load(sourceRule), Set.of());
        noCertainJob(rejected);
        assertTrue(diagnostic(rejected, "JOB_COMPONENT_MISSING"));
    }

    @Test
    void exactContractExplicitAndDefaultBeansAndConventionalFirstCharacter() throws Exception {
        Fixture f = fixture();
        f.job("URLJob", """
                package fixture;
                @Component
                public class URLJob implements JobHandler {
                    public String execute(String param) {
                        return param;
                    }
                    public String execute(int notTheContract) { return "overload"; }
                }
                """);
        f.job("Named", "package fixture; @Component(\"explicitJob\") public class Named implements JobHandler { public String execute(String p) { return p; } }");
        Map<String, Object> result = f.discover();
        assertEquals(Set.of("job:uRLJob", "job:explicitJob"), jobs(result).stream().map(n -> n.get("id").toString()).collect(java.util.stream.Collectors.toSet()));
        assertTrue(values(result, "diagnostics").isEmpty(), result.toString());
        Map<String, Object> job = node(result, "job:uRLJob");
        assertEquals("fixture.URLJob", job.get("className"));
        assertEquals("certain", job.get("certainty"));
        assertNull(job.get("schedule"));
        assertEquals("执行计划存放在数据库中，静态分析不可得", job.get("scheduleExplanation"));
        Map<String, Object> symbol = node(result, "java:fixture.URLJob#execute(String)");
        assertEquals(List.of("String"), symbol.get("paramTypes"));
        assertEquals(Map.of("file", "jobs/src/main/java/fixture/URLJob.java", "startLine", 4, "endLine", 6), symbol.get("evidence"));
        assertEquals(2, values(result, "edges").stream().filter(e -> "job_rule".equals(e.get("kind"))).count());
        assertFalse(ids(result).contains("java:fixture.URLJob#execute(int)"));
    }

    @Test
    void provesIndirectInterfaceSourceMetaAndInheritedExecutionOutsideScanRoots() throws Exception {
        Fixture f = fixture();
        f.write("support/src/main/java/fixture/ChildHandler.java", "package fixture; public interface ChildHandler extends JobHandler {}");
        f.write("support/src/main/java/fixture/Base.java", "package fixture; public abstract class Base implements ChildHandler { public String execute(String p) { return p; } }");
        f.write("support/src/main/java/fixture/JobComponent.java", "package fixture; @Component public @interface JobComponent { String value() default \"\"; }");
        f.write("support/src/main/java/fixture/SecondComponent.java", "package fixture; @JobComponent public @interface SecondComponent {}");
        f.write("support/src/main/java/fixture/Outside.java", "package fixture; @Component public class Outside extends Base {}");
        f.job("Inherited", "package fixture; @SecondComponent public class Inherited extends Base {}");
        f.job("MetaNamed", "package fixture; @JobComponent(\"metaNamed\") public class MetaNamed extends Base {}");
        Map<String, Object> result = f.discover();
        assertEquals(Set.of("job:inherited", "job:metaNamed"), jobs(result).stream().map(n -> n.get("id").toString()).collect(java.util.stream.Collectors.toSet()));
        assertTrue(ids(result).contains("java:fixture.Base#execute(String)"));
        assertFalse(ids(result).contains("java:fixture.Inherited#execute(String)"));
        assertTrue(jobs(result).stream().allMatch(n -> "certain".equals(n.get("certainty"))));
        assertTrue(values(result, "diagnostics").isEmpty(), result.toString());
    }

    @Test
    void refusesAbstractNonComponentUnknownBeanAndUnresolvedAncestorsWithExplicitDiagnostics() throws Exception {
        Fixture f = fixture();
        f.job("AbstractJob", "package fixture; @Component public abstract class AbstractJob implements JobHandler {}");
        f.job("NotAComponent", "package fixture; public class NotAComponent implements JobHandler { public String execute(String p) { return p; } }");
        f.job("Dynamic", "package fixture; @Component(NAME) public class Dynamic implements JobHandler { static final String NAME=\"dynamic\"; public String execute(String p) { return p; } }");
        f.job("Placeholder", "package fixture; @Component(\"${job.name}\") public class Placeholder implements JobHandler { public String execute(String p) { return p; } }");
        f.job("Broken", "package fixture; @Component public class Broken extends MissingBase implements JobHandler { public String execute(String p) { return p; } }");
        Map<String, Object> result = f.discover();
        assertTrue(jobs(result).isEmpty(), result.toString());
        for (String code : Set.of("JOB_CLASS_ABSTRACT", "JOB_COMPONENT_MISSING", "JOB_BEAN_NAME_UNRESOLVED", "JOB_HANDLER_INTERFACE_UNRESOLVED"))
            assertTrue(diagnostic(result, code), code + ": " + result);
        noCertainJob(result);
    }

    @Test
    void sourceNamesakesDoNotProveConfiguredComponentOrHandlerIdentity() throws Exception {
        Fixture f = fixture();
        f.write("support/src/main/java/other/Component.java", "package other; public @interface Component {}");
        f.write("support/src/main/java/other/JobHandler.java", "package other; public interface JobHandler { String execute(String p); }");
        f.job("WrongComponent", "package fixture; import other.Component; @Component public class WrongComponent implements JobHandler { public String execute(String p) { return p; } }");
        f.job("WrongHandler", "package fixture; import other.JobHandler; @Component public class WrongHandler implements JobHandler { public String execute(String p) { return p; } }");
        Map<String, Object> result = f.discover();
        assertTrue(jobs(result).isEmpty());
        assertTrue(diagnostic(result, "JOB_COMPONENT_MISSING"));
    }

    @Test
    void duplicateBeansKeepAllDeclarationsAndHandlersButDowngradeAllRelatedFacts() throws Exception {
        Fixture f = fixture();
        for (String name : List.of("First", "Second")) f.job(name, "package fixture; @Component(\"duplicate\") public class " + name + " implements JobHandler { public String execute(String p) { return p; } }");
        Map<String, Object> result = f.discover();
        Map<String, Object> entry = node(result, "job:duplicate");
        assertEquals("fixture.First", entry.get("className"));
        assertEquals(2, ((List<?>) entry.get("declarations")).size());
        assertEquals(2, values(result, "edges").stream().filter(e -> "handled_by".equals(e.get("kind"))).count());
        Map<String, Object> ruleEdge = values(result, "edges").stream().filter(e -> "job_rule".equals(e.get("kind"))).findFirst().orElseThrow();
        assertEquals(2, ((List<?>) ruleEdge.get("evidences")).size(), "both component declarations must remain on the merged rule edge");
        assertTrue(diagnostic(result, "JOB_BEAN_NAME_COLLISION"));
        noCertainJob(result);
    }

    @Test
    void evenANonHandlerComponentOutsideScansCausesBeanCollision() throws Exception {
        Fixture f = fixture();
        f.write("support/src/main/java/fixture/Collision.java", "package fixture; @Component(\"duplicate\") public class Collision {}");
        f.job("InScan", "package fixture; @Component(\"duplicate\") public class InScan implements JobHandler { public String execute(String p) { return p; } }");
        Map<String, Object> result = f.discover();
        assertEquals("fixture.InScan", node(result, "job:duplicate").get("className"), "className must still refer to an eligible in-scan entry class");
        assertTrue(diagnostic(result, "JOB_BEAN_NAME_COLLISION"));
        noCertainJob(result);
    }

    @Test
    void crossRuleBeanCollisionDowngradesEvenWhenBothClassesInheritTheSameMethod() throws Exception {
        Fixture f = fixture();
        for (String annotation : List.of("FirstComponent", "SecondComponent"))
            f.write("support/src/main/java/fixture/" + annotation + ".java", "package fixture; public @interface " + annotation + " { String value() default \"\"; }");
        f.write("support/src/main/java/fixture/Base.java", "package fixture; public abstract class Base implements JobHandler { public String execute(String p) { return p; } }");
        f.job("First", "package fixture; @FirstComponent(\"shared\") public class First extends Base {}");
        f.job("Second", "package fixture; @SecondComponent(\"shared\") public class Second extends Base {}");
        Map<String, Object> firstRule = rule();
        firstRule.put("componentAnnotation", "fixture.FirstComponent");
        Map<String, Object> secondRule = rule();
        secondRule.put("id", "second-job");
        secondRule.put("componentAnnotation", "fixture.SecondComponent");
        Files.writeString(f.ruleFile, JSON.writeValueAsString(Map.of("rules", List.of(), "jobRules", List.of(firstRule, secondRule))));
        Map<String, Object> result = f.discover(FrameworkRules.load(f.root, f.ruleFile), Set.of());
        assertEquals(1, jobs(result).size());
        assertEquals(2, ((List<?>) node(result, "job:shared").get("declarations")).size());
        assertEquals(1, values(result, "edges").stream().filter(e -> "handled_by".equals(e.get("kind"))).count());
        assertEquals(2, values(result, "edges").stream().filter(e -> "job_rule".equals(e.get("kind"))).count());
        assertTrue(diagnostic(result, "JOB_BEAN_NAME_COLLISION"));
        assertFalse(diagnostic(result, "JOB_RULE_AMBIGUOUS"), "the collision is between beans, not execution methods");
        noCertainJob(result);
    }

    @Test
    void missingOrNonPublicSourceExecutionMethodIsDiagnosedRatherThanInvented() throws Exception {
        Fixture f = fixture();
        f.job("Missing", "package fixture; @Component public class Missing implements JobHandler { public String execute(int p) { return \"wrong\"; } }");
        f.job("PrivateJob", "package fixture; @Component public class PrivateJob implements JobHandler { private String execute(String p) { return p; } }");
        Map<String, Object> result = f.discover();
        assertTrue(jobs(result).isEmpty(), result.toString());
        assertTrue(diagnostic(result, "JOB_ENTRY_METHOD_UNRESOLVED"));
    }

    @Test
    void invalidBasisKeepsObservedCandidatesButMarksRuleAndAllRelatedFactsUnresolved() throws Exception {
        Fixture f = fixture();
        f.job("Good", "package fixture; @Component public class Good implements JobHandler { public String execute(String p) { return p; } }");
        Map<String, Object> rule = rule();
        rule.put("basis", List.of(Map.of("file", HANDLER, "startLine", 2, "endLine", 2, "snippet", "no longer present")));
        Map<String, Object> result = f.discover(f.load(rule), Set.of());
        assertEquals(false, node(result, "rule:fixture-job").get("valid"));
        assertTrue(ids(result).contains("job:good"));
        assertTrue(diagnostic(result, "FRAMEWORK_RULE_BASIS_INVALID"));
        noCertainJob(result);
    }

    @Test
    void duplicateSourceDeclarationsAreNeverSelectedAsCertain() throws Exception {
        Fixture f = fixture();
        f.job("Good", "package fixture; @Component public class Good implements JobHandler { public String execute(String p) { return p; } }");
        Map<String, Object> result = f.discover(f.load(rule()), Set.of("fixture.JobHandler"));
        assertTrue(jobs(result).isEmpty());
        assertTrue(diagnostic(result, "JOB_SOURCE_TYPE_COLLISION"));
    }

    @Test
    void duplicateConfiguredComponentAnnotationIsNeverAssumedToBeUnique() throws Exception {
        Fixture f = fixture();
        f.job("Good", "package fixture; @Component public class Good implements JobHandler { public String execute(String p) { return p; } }");
        Map<String, Object> result = f.discover(f.load(rule()), Set.of(COMPONENT));
        assertTrue(jobs(result).isEmpty());
        assertTrue(diagnostic(result, "JOB_BEAN_NAME_UNRESOLVED"));
        noCertainJob(result);
    }

    @Test
    void acceptsConfiguredComponentFqnAndPreservesSourceErasureAndVarargsSpelling() throws Exception {
        Fixture f = fixture();
        f.write(HANDLER, "package fixture; public interface JobHandler { String execute(java.util.List<String> values, String... names); }\n");
        f.write("support/src/main/java/custom/Task.java", "package custom; public @interface Task { String value() default \"\"; }");
        f.job("Generic", "package fixture; import java.util.List; import custom.Task; @Task public class Generic implements JobHandler { public String execute(List<String> values, String... names) { return \"ok\"; } }");
        Map<String, Object> rule = rule();
        rule.put("componentAnnotation", "custom.Task");
        rule.put("paramTypes", List.of("java.util.List", "java.lang.String[]"));
        rule.put("basis", List.of(Map.of("file", HANDLER, "startLine", 1, "endLine", 1, "snippet", "String execute(java.util.List<String> values, String... names);")));
        Map<String, Object> result = f.discover(f.load(rule), Set.of());
        assertEquals(List.of("List", "String..."), node(result, "java:fixture.Generic#execute(List,String...)").get("paramTypes"));
        assertEquals("certain", node(result, "job:generic").get("certainty"));
    }

    @Test
    void returnsIndependentDeepCopyAndDeterministicResult() throws Exception {
        Fixture f = fixture();
        f.job("Good", "package fixture; @Component public class Good implements JobHandler { public String execute(String p) { return p; } }");
        Map<String, Object> input = input();
        byte[] before = IndexDocument.bytes(input);
        FrameworkRules rules = f.load(rule());
        Map<String, TypeDeclaration<?>> sources = f.sources();
        Map<String, Object> first = JobEntrypoints.discover(input, SCANS, sources, Set.of(), rules);
        Map<String, Object> second = JobEntrypoints.discover(input, SCANS, sources, Set.of(), rules);
        assertArrayEquals(before, IndexDocument.bytes(input));
        assertArrayEquals(IndexDocument.bytes(first), IndexDocument.bytes(second));
        @SuppressWarnings("unchecked") Map<String, Object> source = (Map<String, Object>) first.get("source");
        source.put("commit", "changed");
        assertArrayEquals(before, IndexDocument.bytes(input), "nested maps must also be copied");
        assertFalse(new String(IndexDocument.bytes(second), java.nio.charset.StandardCharsets.UTF_8).contains(f.root.toString()), "no host absolute paths in facts");
    }

    @Test
    void strictOptionalRuleSchemaAndGlobalIdsAreValidated() throws Exception {
        Fixture f = fixture();
        Files.writeString(f.ruleFile, "{\"rules\":[]}");
        assertTrue(FrameworkRules.load(f.root, f.ruleFile).jobRules().isEmpty());
        Files.writeString(f.ruleFile, "{\"jobRules\":[]}");
        assertThrows(IOException.class, () -> FrameworkRules.load(f.root, f.ruleFile), "top-level rules remains required");
        for (String key : rule().keySet()) {
            Map<String, Object> missing = rule(); missing.remove(key);
            assertThrows(IOException.class, () -> f.load(missing), key);
        }
        for (Map.Entry<String, Object> invalid : Map.<String, Object>of(
                "handlerInterface", "JobHandler", "componentAnnotation", "Component", "entryMethod", "not-a-method",
                "beanNameRule", "spring_component", "paramTypes", List.of("String"), "unknown", true).entrySet()) {
            Map<String, Object> bad = rule(); bad.put(invalid.getKey(), invalid.getValue());
            assertThrows(IOException.class, () -> f.load(bad), invalid.getKey());
        }
        Files.writeString(f.ruleFile, JSON.writeValueAsString(Map.of("rules", List.of(), "jobRules", List.of(rule(), rule()))));
        assertThrows(IOException.class, () -> FrameworkRules.load(f.root, f.ruleFile));
        Map<String, Object> repeated = rule(); repeated.put("paramTypes", List.of("java.lang.String", "java.lang.String"));
        assertEquals(2, f.load(repeated).jobRules().get(0).paramTypes().size(), "a signature is not a set");
    }
}
