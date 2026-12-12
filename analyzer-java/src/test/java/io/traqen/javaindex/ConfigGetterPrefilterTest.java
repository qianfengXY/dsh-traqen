package io.traqen.javaindex;

import com.github.javaparser.JavaParser;
import com.github.javaparser.ParserConfiguration;
import com.github.javaparser.ast.body.ClassOrInterfaceDeclaration;
import com.github.javaparser.ast.expr.MethodCallExpr;
import com.github.javaparser.ast.expr.NameExpr;
import com.github.javaparser.resolution.types.ResolvedType;
import com.github.javaparser.symbolsolver.JavaSymbolSolver;
import com.github.javaparser.symbolsolver.resolution.typesolvers.ReflectionTypeSolver;
import java.nio.file.Path;
import java.util.ArrayList;
import java.util.List;
import java.util.Map;
import org.junit.jupiter.api.Test;
import static io.traqen.javaindex.IndexDocument.object;
import static org.junit.jupiter.api.Assertions.*;

/** Isolates the configuration post-pass so other analyzer passes cannot hide solver work. */
class ConfigGetterPrefilterTest {
    private static final class CountedScope extends NameExpr {
        int resolutions;
        CountedScope() { super("receiver"); }
        @Override public ResolvedType calculateResolvedType() {
            resolutions++;
            throw new IllegalStateException("Unresolved fixture receiver");
        }
    }

    private static List<CountedScope> enrich(String declarations, String calls) throws Exception {
        var parser = new JavaParser(new ParserConfiguration().setSymbolResolver(
                new JavaSymbolSolver(new ReflectionTypeSolver())));
        var unit = parser.parse("class Caller { void run() { " + calls + " } }\n" + declarations)
                .getResult().orElseThrow();
        ClassOrInterfaceDeclaration caller = unit.getClassByName("Caller").orElseThrow();
        var method = caller.getMethodsByName("run").get(0);
        List<CountedScope> scopes = new ArrayList<>();
        for (MethodCallExpr call : method.findAll(MethodCallExpr.class)) {
            CountedScope scope = new CountedScope();
            call.setScope(scope);
            scopes.add(scope);
        }
        List<ConfigLinkage.Source> sources = new ArrayList<>();
        sources.add(new ConfigLinkage.Source("Caller", "Fixture.java", caller, Map.of("run", method)));
        unit.getClassByName("Props").ifPresent(props -> sources.add(
                new ConfigLinkage.Source("Props", "Fixture.java", props, Map.of())));
        Map<String, Object> input = object("source", object(), "nodes", List.of(object("id", "run", "kind", "symbol")),
                "edges", List.of(), "diagnostics", List.of());
        Map<String, Object> output = ConfigLinkage.enrich(input, sources,
                ConfigFiles.read(Path.of("."), List.of()), (owner, field, getter) -> false);
        if (!declarations.isEmpty()) {
            // Public primitive fields must actually have been expanded into bindings.
            assertEquals(4, ((List<?>) output.get("nodes")).size());
        }
        return scopes;
    }

    @Test void noBindingsMeansNoGetterReceiverResolution() throws Exception {
        var scopes = enrich("", "receiver.run(); receiver.getPort(); receiver.isReady();");
        assertEquals(List.of(0, 0, 0), scopes.stream().map(scope -> scope.resolutions).toList());
    }

    @Test void globalBindingNamesFilterBeforeResolutionButKeepPotentialGetters() throws Exception {
        var scopes = enrich("""
                @org.springframework.boot.context.properties.ConfigurationProperties("app")
                class Props { public int port; public boolean enabled; public boolean isReady; }
                """, "receiver.run(); receiver.getOther(); receiver.getPort(); receiver.isEnabled(); receiver.isReady(); receiver.getPort(1);");
        assertEquals(List.of(0, 0, 1, 1, 1, 0), scopes.stream().map(scope -> scope.resolutions).toList());
    }
}
