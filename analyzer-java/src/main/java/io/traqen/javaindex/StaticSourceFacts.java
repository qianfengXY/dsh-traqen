package io.traqen.javaindex;

import com.github.javaparser.ast.*;
import com.github.javaparser.ast.body.*;
import com.github.javaparser.ast.expr.*;
import com.github.javaparser.ast.type.*;
import java.util.*;
import static io.traqen.javaindex.IndexDocument.object;

/** Bounded syntax-only helpers. Never inspect dependencies or execute project code. */
final class StaticSourceFacts {
    private StaticSourceFacts() { }
    static Map<String, Object> evidence(String file, Node node) {
        var range = node.getRange().orElseThrow();
        return object("file", file, "startLine", range.begin.line, "endLine", range.end.line);
    }
    @SuppressWarnings("unchecked") static List<Map<String, Object>> maps(Object value) {
        return value instanceof List<?> ? (List<Map<String, Object>>) value : List.of();
    }
    @SuppressWarnings("unchecked") static Map<String, Object> map(Object value) {
        return value instanceof Map<?, ?> ? (Map<String, Object>) value : Map.of();
    }
    static String qualify(Node context, String name, Set<String> known) {
        if (name.contains(".")) return name;
        var unit = context.findCompilationUnit().orElse(null);
        if (unit == null) return name;
        String pkg = unit.getPackageDeclaration().map(p -> p.getNameAsString() + ".").orElse("");
        // Local declarations can shadow imported framework identities. Be conservative even
        // for nested declarations whose exact lexical visibility is not modeled here.
        if (unit.findAll(TypeDeclaration.class).stream().anyMatch(t -> t.getNameAsString().equals(name))) return pkg + name;
        // Explicit imports take precedence over wildcard imports.
        for (var i : unit.getImports()) if (!i.isStatic() && !i.isAsterisk()
                && i.getName().getIdentifier().equals(name)) return i.getNameAsString();
        if (known.contains(pkg + name)) return pkg + name;
        List<String> wildcards = unit.getImports().stream().filter(i -> !i.isStatic() && i.isAsterisk())
                .map(i -> i.getNameAsString() + "." + name).filter(known::contains).distinct().toList();
        if (wildcards.size() == 1) return wildcards.get(0);
        if (Set.of("String", "Object", "Long", "Integer", "Short", "Byte", "Boolean", "Double", "Float", "Number", "Void", "Character").contains(name))
            return "java.lang." + name;
        return pkg + name;
    }
    static boolean annotation(AnnotationExpr a, String fqn) {
        return qualify(a, a.getNameAsString(), Set.of(fqn)).equals(fqn);
    }
    static Optional<AnnotationExpr> annotation(Node node, String fqn) {
        return node instanceof com.github.javaparser.ast.nodeTypes.NodeWithAnnotations<?> annotated
                ? annotated.getAnnotations().stream().filter(a -> annotation(a, fqn)).findFirst() : Optional.empty();
    }
    static Optional<Expression> attribute(AnnotationExpr a, String name) {
        if (a.isSingleMemberAnnotationExpr() && name.equals("value")) return Optional.of(a.asSingleMemberAnnotationExpr().getMemberValue());
        if (a.isNormalAnnotationExpr()) return a.asNormalAnnotationExpr().getPairs().stream()
                .filter(p -> p.getNameAsString().equals(name)).map(MemberValuePair::getValue).findFirst();
        return Optional.empty();
    }
    static Optional<String> string(Expression e) { return string(e, new HashSet<>(), 0); }
    private static Optional<String> string(Expression e, Set<Node> seen, int depth) {
        if (depth > 32 || !seen.add(e)) return Optional.empty();
        if (e.isStringLiteralExpr()) return Optional.of(e.asStringLiteralExpr().asString());
        if (e.isTextBlockLiteralExpr()) return Optional.of(e.asTextBlockLiteralExpr().asString());
        if (e.isEnclosedExpr()) return string(e.asEnclosedExpr().getInner(), seen, depth + 1);
        if (e.isBinaryExpr() && e.asBinaryExpr().getOperator() == BinaryExpr.Operator.PLUS) {
            var left = string(e.asBinaryExpr().getLeft(), new HashSet<>(seen), depth + 1);
            var right = string(e.asBinaryExpr().getRight(), new HashSet<>(seen), depth + 1);
            if (left.isPresent() && right.isPresent()) return Optional.of(left.get() + right.get());
        }
        // Only constant fields in the lexical type, never mutable/local variables.
        if (e.isNameExpr()) {
            String name = e.asNameExpr().getNameAsString();
            MethodDeclaration method = e.findAncestor(MethodDeclaration.class).orElse(null);
            if (method != null && (method.getParameters().stream().anyMatch(p -> p.getNameAsString().equals(name))
                    || method.findAll(VariableDeclarator.class).stream().anyMatch(v -> v.getNameAsString().equals(name)))) return Optional.empty();
            TypeDeclaration<?> owner = e.findAncestor(TypeDeclaration.class).orElse(null);
            if (owner != null) for (FieldDeclaration field : owner.getFields()) if (field.isFinal() || owner.isClassOrInterfaceDeclaration() && owner.asClassOrInterfaceDeclaration().isInterface())
                for (VariableDeclarator variable : field.getVariables()) if (variable.getNameAsString().equals(e.asNameExpr().getNameAsString()) && variable.getInitializer().isPresent())
                    return string(variable.getInitializer().get(), seen, depth + 1);
        }
        return Optional.empty();
    }
    static String type(Type t, Node context, Set<String> known, Map<String, String> bindings) {
        if (t.isArrayType()) return type(t.asArrayType().getComponentType(), context, known, bindings) + "[]";
        if (t.isPrimitiveType() || t.isVoidType()) return t.asString();
        if (t.isClassOrInterfaceType()) {
            String name = t.asClassOrInterfaceType().getNameWithScope();
            return bindings.getOrDefault(name, qualify(context, name, known));
        }
        return "?";
    }
    static Optional<Type> receiver(Expression e, MethodDeclaration method, TypeDeclaration<?> owner) {
        if (e.isEnclosedExpr()) return receiver(e.asEnclosedExpr().getInner(), method, owner);
        if (e.isCastExpr()) return Optional.of(e.asCastExpr().getType());
        String field = null;
        if (e.isNameExpr()) {
            String name = e.asNameExpr().getNameAsString();
            // A parameter or local shadows fields; ambiguous local scopes are not guessed.
            for (Parameter p : method.getParameters()) if (p.getNameAsString().equals(name)) return Optional.of(p.getType());
            var locals = method.findAll(VariableDeclarator.class).stream().filter(v -> v.getNameAsString().equals(name)
                    && v.getBegin().isPresent() && e.getBegin().isPresent() && v.getBegin().get().isBefore(e.getBegin().get()))
                    .filter(v -> v.findAncestor(com.github.javaparser.ast.stmt.BlockStmt.class)
                            .map(b -> b.isAncestorOf(e)).orElse(false)).toList();
            if (locals.size() == 1) return Optional.of(locals.get(0).getType());
            if (!locals.isEmpty()) return Optional.empty();
            field = name;
        } else if (e.isFieldAccessExpr() && e.asFieldAccessExpr().getScope().isThisExpr()) field = e.asFieldAccessExpr().getNameAsString();
        if (field != null) for (FieldDeclaration f : owner.getFields()) for (VariableDeclarator v : f.getVariables())
            if (v.getNameAsString().equals(field)) return Optional.of(v.getType());
        return Optional.empty();
    }
    static String edgeKey(Map<String, Object> e) {
        return e.get("from") + "\0" + e.get("to") + "\0" + e.get("kind") + (e.containsKey("mocked") ? "\0" + e.get("mocked") : "");
    }
    static void edge(List<Map<String, Object>> edges, String from, String to, String kind,
                     Map<String, Object> at, String operation) {
        var edge = object("from", from, "to", to, "kind", kind, "origin", "derived", "certainty", "certain", "evidence", at);
        if (operation != null) edge.put("operation", operation);
        mergeEdge(edges, edge);
    }
    static void mergeEdge(List<Map<String, Object>> edges, Map<String, Object> edge) {
        for (var prior : edges) if (edgeKey(prior).equals(edgeKey(edge))) {
            TreeMap<String, Map<String, Object>> evidence = new TreeMap<>();
            for (var e : List.of(prior, edge)) {
                var at = map(e.get("evidence")); evidence.put(IndexDocument.evidenceKey(at), at);
                for (var extra : maps(e.get("evidences"))) evidence.put(IndexDocument.evidenceKey(extra), extra);
            }
            prior.put("evidence", evidence.firstEntry().getValue());
            if (evidence.size() > 1) prior.put("evidences", new ArrayList<>(evidence.values()));
            return;
        }
        edges.add(edge);
    }
    static void diagnostic(List<Map<String, Object>> diagnostics, String code, String message, String file, Node at) {
        var d = object("code", code, "message", message, "evidence", evidence(file, at));
        if (!diagnostics.contains(d)) diagnostics.add(d);
    }
    static void sort(Map<String, Object> doc, Map<String, Map<String, Object>> nodes,
                     List<Map<String, Object>> edges, List<Map<String, Object>> diagnostics) {
        edges.sort(Comparator.comparing(StaticSourceFacts::edgeKey));
        diagnostics.sort(Comparator.comparing(d -> IndexDocument.evidenceKey(map(d.get("evidence"))) + "\0" + d.get("code") + "\0" + d.get("message")));
        doc.put("nodes", new ArrayList<>(new TreeMap<>(nodes).values()));
        doc.put("edges", edges); doc.put("diagnostics", diagnostics);
    }
}
