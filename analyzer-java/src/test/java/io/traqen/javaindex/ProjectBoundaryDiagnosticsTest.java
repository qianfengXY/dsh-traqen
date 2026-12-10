package io.traqen.javaindex;

import com.github.javaparser.StaticJavaParser;
import com.github.javaparser.ast.body.TypeDeclaration;
import java.util.*;
import org.junit.jupiter.api.Test;
import static org.junit.jupiter.api.Assertions.*;
import static io.traqen.javaindex.IndexDocument.object;

class ProjectBoundaryDiagnosticsTest {
    private static final String ANNOTATION = "import org.springframework.web.bind.annotation.RestController;\n";
    private static Map<String, DataOperationAdapter.Source> sources(String... values) {
        Map<String, DataOperationAdapter.Source> result = new TreeMap<>();
        for (int i = 0; i < values.length; i++) {
            var unit = StaticJavaParser.parse(values[i]);
            String pkg = unit.getPackageDeclaration().map(p -> p.getNameAsString() + ".").orElse("");
            for (TypeDeclaration<?> type : unit.findAll(TypeDeclaration.class)) {
                List<String> names = new ArrayList<>(List.of(type.getNameAsString()));
                for (com.github.javaparser.ast.Node parent = type.getParentNode().orElse(null); parent != null; parent = parent.getParentNode().orElse(null))
                    if (parent instanceof TypeDeclaration<?> outer) names.add(outer.getNameAsString());
                Collections.reverse(names);
                String name = pkg + String.join(".", names);
                result.put(name, new DataOperationAdapter.Source(name, "module" + i + "/src/main/java/Fixture.java", type));
            }
        }
        return result;
    }
    private static Map<String, Object> document() {
        return object("nodes", List.of(object("id", "sentinel-node")), "edges", List.of(object("id", "sentinel-edge")), "diagnostics", new ArrayList<>());
    }
    private static List<Map<String, Object>> diagnostics(Map<String, Object> d) { return StaticSourceFacts.maps(d.get("diagnostics")); }

    @Test void missingGeneratedOrExternalParentWarnsWithoutInventingRoutesOrClaimingGeneration() {
        var source = sources("package web; " + ANNOTATION + "import api.GeneratedApi; @RestController class C implements GeneratedApi { public void noMapping() {} }");
        var d = document();
        Object nodes = d.get("nodes"), edges = d.get("edges");
        ProjectBoundaryDiagnostics.controllers(d, source, Set.of());
        assertEquals(1, diagnostics(d).size());
        assertEquals("CONTROLLER_PARENT_UNRESOLVED", diagnostics(d).get(0).get("code"));
        assertTrue(diagnostics(d).get(0).get("message").toString().contains("可能来自构建生成代码或外部依赖"));
        assertFalse(diagnostics(d).get(0).get("message").toString().contains("接口定义在构建生成代码中"));
        assertSame(nodes, d.get("nodes")); assertSame(edges, d.get("edges"));
        ProjectBoundaryDiagnostics.controllers(d, source, Set.of());
        assertEquals(1, diagnostics(d).size(), "Idempotent diagnostic projection");
    }

    @Test void ordinaryApiSuffixDoesNotProveGenerationAndKnownJdkParentsAreNotRouteWarnings() {
        var d = document();
        ProjectBoundaryDiagnostics.controllers(d, sources("package p; " + ANNOTATION + "import vendor.ExternalApi; @RestController class C implements ExternalApi, java.io.Serializable {}"), Set.of());
        assertEquals(1, diagnostics(d).size());
        assertTrue(diagnostics(d).get(0).get("message").toString().contains("外部依赖"));
    }

    @Test void nonControllerAndCustomControllerAnnotationsDoNotTrigger() {
        var d = document();
        ProjectBoundaryDiagnostics.controllers(d, sources("package p; class C implements MissingApi {}",
                "package q; @interface RestController {} @RestController class C implements MissingApi {}"), Set.of());
        assertTrue(diagnostics(d).isEmpty());
        var samePackage = document();
        ProjectBoundaryDiagnostics.controllers(samePackage, sources("package p; @interface RestController {}",
                "package p; import org.springframework.web.bind.annotation.*; @RestController class C implements MissingApi {}"), Set.of());
        assertTrue(diagnostics(samePackage).isEmpty());
    }

    @Test void submittedParentAcrossModulesNestedTypesAndWildcardIsPresentDespiteUnresolvedDependencies() {
        var source = sources("package api; public interface Api extends AbsentDependency {}",
                "package api; public class Outer { public interface Nested extends OtherMissing {} }",
                "package web; " + ANNOTATION + "import api.Api; @RestController class C implements Api {}",
                "package web; " + ANNOTATION + "import api.*; @RestController class W implements Api {}",
                "package web; " + ANNOTATION + "import api.Outer; @RestController class N implements Outer.Nested {}");
        var d = document();
        ProjectBoundaryDiagnostics.controllers(d, source, Set.of());
        assertTrue(diagnostics(d).isEmpty(), "No resolver failure may erase submitted parents");
    }

    @Test void ambiguousDuplicateAndFailedSourceRemainUnknown() {
        var source = sources("package p; " + ANNOTATION + "import x.*; import y.*; @RestController class C implements Api {}",
                "package q; " + ANNOTATION + "import duplicate.Api; @RestController class D implements Api {}");
        var d = document();
        ProjectBoundaryDiagnostics.controllers(d, source, Set.of("duplicate.Api"));
        assertTrue(diagnostics(d).isEmpty());
        var failed = document();
        failed.put("diagnostics", new ArrayList<>(List.of(object("code", "JAVA_PARSE_ERROR", "message", "invalid source",
                "evidence", object("file", "other/src/main/java/Api.java", "startLine", 1, "endLine", 1)))));
        ProjectBoundaryDiagnostics.controllers(failed, sources("package p; " + ANNOTATION + "import other.Api; @RestController class C implements Api {}"), Set.of());
        assertEquals(1, diagnostics(failed).size());
    }

    @Test void missingSuperclassIsDescribedAsParentTypeNotNecessarilyAnInterface() {
        var d = document();
        ProjectBoundaryDiagnostics.controllers(d, sources("package p; " + ANNOTATION + "import ext.Base; @RestController class C extends Base {}"), Set.of());
        assertEquals(1, diagnostics(d).size());
        assertTrue(diagnostics(d).get(0).get("message").toString().contains("父接口/父类"));
    }
}
