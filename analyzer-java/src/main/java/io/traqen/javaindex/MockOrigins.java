package io.traqen.javaindex;

import com.github.javaparser.ast.*;
import com.github.javaparser.ast.body.*;
import com.github.javaparser.ast.expr.*;
import com.github.javaparser.resolution.declarations.ResolvedValueDeclaration;
import java.util.*;

/** Positive source provenance only. Never decides that an InjectMocks/Autowired field is a mock. */
final class MockOrigins {
    private static final Set<String> MOCK_ANNOTATIONS = Set.of("org.mockito.Mock",
            "org.springframework.boot.test.mock.mockito.MockBean",
            "org.springframework.test.context.bean.override.mockito.MockitoBean");

    private final Map<String, List<AssignExpr>> assignments = new HashMap<>();
    MockOrigins(Collection<? extends Node> sources) {
        for (Node source : sources) for (AssignExpr assignment : source.findAll(AssignExpr.class)) {
            if (assignment.getOperator() != AssignExpr.Operator.ASSIGN) continue;
            try {
                ResolvedValueDeclaration target;
                if (assignment.getTarget() instanceof NameExpr name) target = name.resolve();
                else if (assignment.getTarget() instanceof FieldAccessExpr field) target = field.resolve();
                else continue;
                Node declaration = valueNode(target);
                if (declaration != null) assignments.computeIfAbsent(key(declaration), k -> new ArrayList<>()).add(assignment);
            } catch (RuntimeException | StackOverflowError ignored) { }
        }
    }

    boolean mockedCall(MethodCallExpr call, Set<String> parameters) {
        if (call.getScope().map(s -> mocked(s, parameters)).orElse(false)) return true;
        for (Node parent = call.getParentNode().orElse(null); parent != null; parent = parent.getParentNode().orElse(null)) {
            if (parent instanceof MethodDeclaration) break;
            if (parent instanceof MethodCallExpr wrapper && (mockito(wrapper, "when") || mockito(wrapper, "verify"))) {
                // Only wrapper arguments, not unrelated calls in a fluent receiver chain.
                for (Expression argument : wrapper.getArguments()) if (contains(argument, call)) return true;
            }
        }
        return false;
    }

    boolean mocked(Expression expression, Set<String> parameters) {
        return mocked(expression, parameters, new HashSet<>(), 0);
    }
    private boolean mocked(Expression expression, Set<String> parameters, Set<String> seen, int depth) {
        if (depth > 64) return false;
        if (expression instanceof EnclosedExpr enclosed) return mocked(enclosed.getInner(), parameters, seen, depth + 1);
        if (expression instanceof CastExpr cast) return mocked(cast.getExpression(), parameters, seen, depth + 1);
        if (expression instanceof MethodCallExpr call)
            return mockito(call, "mock") || mockito(call, "verify");
        ResolvedValueDeclaration value;
        try {
            if (expression instanceof NameExpr name) value = name.resolve();
            else if (expression instanceof FieldAccessExpr field) value = field.resolve();
            else return false;
            Node declaration = valueNode(value);
            if (declaration == null) return false;
            String key = key(declaration);
            if (parameters.contains(key)) return true;
            if (!seen.add(key)) return false;
            if (declaration instanceof Parameter parameter && parameter.getAnnotations().stream()
                    .anyMatch(a -> MOCK_ANNOTATIONS.stream().anyMatch(n -> CallChainAnalyzer.annotationMatches(a, n)))) return true;
            if (declaration instanceof VariableDeclarator variable) {
                Node parent = variable.getParentNode().orElse(null);
                if (parent instanceof FieldDeclaration field && field.getAnnotations().stream()
                        .anyMatch(a -> MOCK_ANNOTATIONS.stream().anyMatch(n -> CallChainAnalyzer.annotationMatches(a, n)))) return true;
                if (variable.getInitializer().map(v -> mocked(v, parameters, seen, depth + 1)).orElse(false)) return true;
                // Fields retain positive may-mock assignments anywhere in authorized test ASTs,
                // including setup methods. This does not execute or infer lifecycle ordering.
                // Locals only retain assignments preceding the use in the same declaration scope.
                for (AssignExpr assignment : assignments.getOrDefault(key, List.of())) {
                    if (!(parent instanceof FieldDeclaration)
                            && assignment.getBegin().orElseThrow().isAfter(expression.getBegin().orElseThrow())) continue;
                    if (mocked(assignment.getValue(), parameters, new HashSet<>(seen), depth + 1)) return true;
                }
            }
        } catch (RuntimeException | StackOverflowError ignored) { }
        return false;
    }

    static boolean mockito(MethodCallExpr call, String name) {
        if (!call.getNameAsString().equals(name)) return false;
        try {
            String owner = call.resolve().declaringType().getQualifiedName();
            return owner.equals("org.mockito.Mockito") || name.equals("verify") && owner.equals("org.mockito.InOrder");
        }
        catch (RuntimeException | StackOverflowError ignored) {
            CompilationUnit unit = call.findCompilationUnit().orElse(null);
            if (unit == null) return false;
            if (call.getScope().isPresent()) {
                Expression receiver = call.getScope().orElseThrow();
                try {
                    // A resolved variable named Mockito is not the imported utility type.
                    if (receiver instanceof NameExpr value) { value.resolve(); return false; }
                    if (receiver instanceof FieldAccessExpr value) { value.resolve(); return false; }
                } catch (RuntimeException | StackOverflowError ignoredValue) { }
                String scope = receiver.toString();
                if (scope.equals("org.mockito.Mockito")) return true;
                if (!scope.equals("Mockito") || unit.findAll(TypeDeclaration.class).stream()
                        .anyMatch(t -> t.getNameAsString().equals("Mockito"))) return false;
                return unit.getImports().stream().anyMatch(i -> !i.isStatic() && !i.isAsterisk()
                        && i.getNameAsString().equals("org.mockito.Mockito"));
            }
            if (unit.findAll(MethodDeclaration.class).stream().anyMatch(m -> m.getNameAsString().equals(name))) return false;
            List<ImportDeclaration> exact = unit.getImports().stream().filter(i -> i.isStatic() && !i.isAsterisk()
                    && i.getName().getIdentifier().equals(name)).toList();
            if (!exact.isEmpty()) return exact.size() == 1 && exact.get(0).getNameAsString().equals("org.mockito.Mockito." + name);
            List<ImportDeclaration> stars = unit.getImports().stream().filter(i -> i.isStatic() && i.isAsterisk()).toList();
            return stars.size() == 1 && stars.get(0).getNameAsString().equals("org.mockito.Mockito");
        }
    }
    static String key(Node node) {
        return node.findCompilationUnit().flatMap(CompilationUnit::getStorage).map(s -> s.getPath().toAbsolutePath().normalize().toString()).orElse("")
                + ":" + node.getRange().orElseThrow() + ":" + node.getClass().getSimpleName();
    }
    private static boolean contains(Node container, Node target) {
        for (Node at = target; at != null; at = at.getParentNode().orElse(null)) if (at == container) return true;
        return false;
    }
    private static Node valueNode(ResolvedValueDeclaration value) {
        Node node = value.toAst().orElse(null);
        if (node instanceof FieldDeclaration field)
            return field.getVariables().stream().filter(v -> v.getNameAsString().equals(value.getName())).findFirst().orElse(null);
        if (node instanceof VariableDeclarationExpr variables)
            return variables.getVariables().stream().filter(v -> v.getNameAsString().equals(value.getName())).findFirst().orElse(null);
        return node;
    }
}
