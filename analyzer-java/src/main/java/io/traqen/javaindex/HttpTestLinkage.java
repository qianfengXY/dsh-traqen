package io.traqen.javaindex;

import com.github.javaparser.ast.*;
import com.github.javaparser.ast.body.*;
import com.github.javaparser.ast.expr.*;
import java.util.*;
import java.util.regex.Pattern;
import static io.traqen.javaindex.IndexDocument.object;
import static io.traqen.javaindex.StaticSourceFacts.*;

/** Source-only HTTP test links. This proves a request/handler association, not execution. */
final class HttpTestLinkage {
    private static final String MVC = "org.springframework.test.web.servlet.MockMvc";
    private static final String BUILDERS = "org.springframework.test.web.servlet.request.MockMvcRequestBuilders";
    private static final String CLIENT = "org.springframework.test.web.reactive.server.WebTestClient";
    private static final Set<String> VERBS = Set.of("get", "post", "put", "patch", "delete", "head", "options");
    private record Request(String framework, String verb, Expression path, List<Expression> variables, Node evidence) { }
    private record Route(Map<String, Object> entry, String target, Pattern pattern, int specificity, boolean certain, boolean opaque) { }
    private HttpTestLinkage() { }

    static void enrich(Map<String, Object> document, Map<String, DataOperationAdapter.Source> sources) {
        var diagnostics = new ArrayList<>(maps(document.get("diagnostics")));
        Map<String, Map<String, Object>> nodes = new TreeMap<>();
        for (var n : maps(document.get("nodes"))) nodes.put((String) n.get("id"), n);
        var edges = new ArrayList<>(maps(document.get("edges")));
        var routes = routes(nodes, edges);
        boolean touched = false;
        for (var test : nodes.values()) {
            if (!"test".equals(test.get("kind"))) continue;
            var source = sources.get(test.get("className")); if (source == null) continue;
            MethodDeclaration method = source.ast().getMethods().stream().filter(m -> m.getNameAsString().equals(test.get("methodName"))
                    && evidence(source.file(), m).equals(test.get("evidence"))).findFirst().orElse(null);
            if (method == null) continue;
            ArrayDeque<MethodDeclaration> pending = new ArrayDeque<>(); pending.add(method);
            Set<MethodDeclaration> seen = Collections.newSetFromMap(new IdentityHashMap<>());
            while (!pending.isEmpty()) {
                MethodDeclaration current = pending.removeFirst(); if (!seen.add(current)) continue;
                for (MethodCallExpr call : current.findAll(MethodCallExpr.class)) {
                    if (call.findAncestor(MethodDeclaration.class).orElse(null) != current) continue;
                    var request = request(call, current, source.ast(), sources.keySet());
                    if (request.isPresent()) {
                        touched = true; var r = request.get();
                        Optional<String> path = requestPath(r);
                        if (path.isEmpty() || !path.get().startsWith("/") || r.verb().isEmpty()) {
                            diagnostic(diagnostics, "HTTP_TEST_REQUEST_DYNAMIC", "HTTP test request method/path is not statically established; no handler guessed", source.file(), r.evidence()); continue;
                        }
                        String normalized = path.get().split("[?#]", 2)[0];
                        var matches = routes.stream().filter(route -> (r.verb().equals(route.entry().get("httpMethod")) || "ANY".equals(route.entry().get("httpMethod")))
                                && route.pattern().matcher(normalized).matches()).toList();
                        if (matches.stream().anyMatch(Route::opaque)) {
                            diagnostic(diagnostics, "HTTP_TEST_HANDLER_AMBIGUOUS", "An unresolved/unsupported HTTP mapping may intercept this request; no handler guessed", source.file(), r.evidence()); continue;
                        }
                        int best = matches.stream().mapToInt(Route::specificity).max().orElse(-1);
                        var candidates = matches.stream().filter(route -> route.specificity() == best).toList();
                        // A candidate must be unique, including overloaded/conditional mappings.
                        if (candidates.size() != 1 || !candidates.get(0).certain()) {
                            diagnostic(diagnostics, candidates.isEmpty() ? "HTTP_TEST_HANDLER_UNRESOLVED" : "HTTP_TEST_HANDLER_AMBIGUOUS",
                                    candidates.isEmpty() ? "Static HTTP test request has no certain source handler" : "Static HTTP test request has multiple source handlers; no handler guessed", source.file(), r.evidence()); continue;
                        }
                        var route = candidates.get(0); var at = evidence(source.file(), r.evidence());
                        var requestSource = object("framework", r.framework(), "httpMethod", r.verb(), "path", path.get(), "entrypoint", route.entry().get("id"), "evidence", at);
                        string(r.path()).filter(template -> !template.equals(path.get())).ifPresent(template -> requestSource.put("template", template));
                        var edge = object("from", test.get("id"), "to", route.target(), "kind", "exercises", "origin", "derived", "certainty", "certain", "evidence", at, "mocked", false);
                        mergeEdge(edges, edge);
                        var merged = edges.stream().filter(e -> edgeKey(e).equals(edgeKey(edge))).findFirst().orElseThrow();
                        var requests = new ArrayList<>(maps(merged.get("requestSources")));
                        if (!requests.contains(requestSource)) requests.add(requestSource);
                        requests.sort(Comparator.comparing(e -> e.get("framework") + "\0" + e.get("httpMethod") + "\0" + e.get("path") + "\0" + IndexDocument.evidenceKey(map(e.get("evidence")))));
                        merged.put("requestSources", requests);
                    }
                    // Bounded, declaration-only helpers in this authorized test type. Do not
                    // guess external helpers, dynamic dispatch or argument substitutions.
                    if (call.getScope().isEmpty() || call.getScope().get().isThisExpr()) {
                        var helpers = source.ast().getMethodsByName(call.getNameAsString()).stream().filter(m -> m.getParameters().size() == call.getArguments().size()).toList();
                        if (helpers.size() == 1 && helpers.get(0).getBody().isPresent()) pending.add(helpers.get(0));
                    }
                }
            }
        }
        // In particular, ruoyi without HTTP request tests remains byte-for-byte untouched.
        if (touched) sort(document, nodes, edges, diagnostics);
    }
    private static List<Route> routes(Map<String, Map<String, Object>> nodes, List<Map<String, Object>> edges) {
        List<Route> result = new ArrayList<>();
        for (var edge : edges) if ("handled_by".equals(edge.get("kind"))) {
            var entry = nodes.get(edge.get("from"));
            if (entry == null || !"http".equals(entry.get("protocol"))) continue;
            // The HTTP analyzer already marks unsupported mapping conditions unresolved.
            String path = (String) entry.get("path"); if (path == null) continue;
            if (!Boolean.TRUE.equals(entry.get("pathResolved"))) {
                result.add(new Route(entry, (String) edge.get("to"), Pattern.compile(".*"), 0, false, true)); continue;
            }
            StringBuilder regex = new StringBuilder("^"); int specificity = 0; boolean supported = true;
            for (String segment : path.split("/", -1)) {
                if (regex.length() > 1) regex.append('/');
                if (segment.startsWith("{") && segment.endsWith("}")) {
                    String body = segment.substring(1, segment.length() - 1); int colon = body.indexOf(':');
                    // Route regex / catch-all semantics are not guessed.
                    if (colon >= 0 || body.startsWith("*")) { regex.append(".*"); supported = false; break; }
                    regex.append("[^/]+");
                } else if (segment.contains("*") || segment.contains("?") || segment.contains("{") || segment.contains("}")) { regex.append(".*"); supported = false; break; }
                else { regex.append(Pattern.quote(segment)); specificity += segment.length() + (segment.isEmpty() ? 0 : 1000); }
            }
            result.add(new Route(entry, (String) edge.get("to"), Pattern.compile(regex.append('$').toString()), specificity,
                    supported && "certain".equals(edge.get("certainty")) && "certain".equals(entry.get("certainty")), !supported));
        }
        return result;
    }
    private static Optional<Request> request(MethodCallExpr call, MethodDeclaration method, TypeDeclaration<?> owner, Set<String> known) {
        if (call.getNameAsString().equals("perform") && call.getScope().isPresent() && isType(call.getScope().get(), method, owner, MVC, known)) {
            MethodCallExpr builder = call.getArguments().size() == 1 ? builder(call.getArgument(0), owner, known) : null;
            if (builder == null) return Optional.of(new Request("MockMvc", "", null, List.of(), call));
            String verb = builder.getNameAsString(); int path = 0;
            if (verb.equals("request")) { verb = builder.getArguments().isEmpty() ? "" : httpMethod(builder.getArgument(0), known); path = 1; }
            else verb = verb.toUpperCase(Locale.ROOT);
            return Optional.of(new Request("MockMvc", verb, builder.getArguments().size() > path ? builder.getArgument(path) : null,
                    builder.getArguments().stream().skip(path + 1).toList(), builder));
        }
        if (call.getNameAsString().equals("exchange") && call.getScope().isPresent()) {
            Expression cursor = call.getScope().get(); MethodCallExpr uri = null;
            while (cursor.isMethodCallExpr()) {
                var part = cursor.asMethodCallExpr();
                if (part.getNameAsString().equals("uri")) uri = part;
                if ((VERBS.contains(part.getNameAsString()) || part.getNameAsString().equals("method")) && part.getScope().isPresent()
                        && isType(part.getScope().get(), method, owner, CLIENT, known)) {
                    String verb = part.getNameAsString().equals("method") ? (part.getArguments().size() == 1 ? httpMethod(part.getArgument(0), known) : "") : part.getNameAsString().toUpperCase(Locale.ROOT);
                    return Optional.of(new Request("WebTestClient", verb, uri != null && !uri.getArguments().isEmpty() ? uri.getArgument(0) : null,
                            uri == null ? List.of() : uri.getArguments().stream().skip(1).toList(), uri == null ? part : uri));
                }
                if (part.getScope().isEmpty()) break; cursor = part.getScope().get();
            }
        }
        return Optional.empty();
    }
    private static boolean isType(Expression e, MethodDeclaration method, TypeDeclaration<?> owner, String fqn, Set<String> known) {
        Set<String> identities = new HashSet<>(known); identities.add(fqn);
        return receiver(e, method, owner).map(t -> type(t, e, identities, Map.of()).equals(fqn)).orElse(false);
    }
    private static MethodCallExpr builder(Expression expression, TypeDeclaration<?> owner, Set<String> known) {
        Set<String> identities = new HashSet<>(known); identities.add(BUILDERS);
        Expression cursor = expression;
        while (cursor.isMethodCallExpr()) {
            var part = cursor.asMethodCallExpr(); String name = part.getNameAsString();
            if (VERBS.contains(name) || name.equals("request")) {
                if (part.getScope().isPresent() && !shadowed(part.getScope().get()) && part.getScope().get().isNameExpr()
                        && qualify(part, part.getScope().get().asNameExpr().getNameAsString(), identities).equals(BUILDERS)) return part;
                if (part.getScope().isPresent() && !shadowed(part.getScope().get()) && part.getScope().get().toString().equals(BUILDERS)) return part;
                if (part.getScope().isEmpty() && owner.getMethodsByName(name).isEmpty() && part.findCompilationUnit().orElseThrow().getImports().stream()
                        .anyMatch(i -> i.isStatic() && (i.isAsterisk() && i.getNameAsString().equals(BUILDERS) || i.getNameAsString().equals(BUILDERS + "." + name)))) return part;
            }
            if (part.getScope().isEmpty()) break; cursor = part.getScope().get();
        }
        return null;
    }
    private static Optional<String> requestPath(Request request) {
        if (request.path() == null) return Optional.empty();
        var template = string(request.path()); if (template.isEmpty()) return Optional.empty();
        var matcher = Pattern.compile("\\{[^{}]+}").matcher(template.get());
        StringBuffer result = new StringBuffer(); int index = 0;
        while (matcher.find()) {
            if (index >= request.variables().size()) return Optional.empty();
            var value = uriValue(request.variables().get(index++), new HashSet<>(), 0);
            if (value.isEmpty() || value.get().chars().anyMatch(c -> "/?#{}%".indexOf(c) >= 0)) return Optional.empty();
            matcher.appendReplacement(result, java.util.regex.Matcher.quoteReplacement(value.get()));
        }
        if (index != request.variables().size()) return Optional.empty();
        matcher.appendTail(result); return Optional.of(result.toString());
    }
    private static Optional<String> uriValue(Expression e, Set<Node> seen, int depth) {
        if (depth > 32 || !seen.add(e)) return Optional.empty();
        var text = string(e); if (text.isPresent()) return text;
        try {
            if (e.isIntegerLiteralExpr()) return Optional.of(e.asIntegerLiteralExpr().asNumber().toString());
            if (e.isLongLiteralExpr()) return Optional.of(e.asLongLiteralExpr().asNumber().toString());
        } catch (NumberFormatException ex) { return Optional.empty(); }
        if (e.isEnclosedExpr()) return uriValue(e.asEnclosedExpr().getInner(), seen, depth + 1);
        if (e.isUnaryExpr() && e.asUnaryExpr().getOperator() == UnaryExpr.Operator.MINUS)
            return uriValue(e.asUnaryExpr().getExpression(), seen, depth + 1).filter(s -> s.matches("[0-9]+")).map(s -> "-" + s);
        if (e.isNameExpr()) {
            String name = e.asNameExpr().getNameAsString();
            var method = e.findAncestor(MethodDeclaration.class).orElse(null);
            if (method != null && (method.getParameters().stream().anyMatch(p -> p.getNameAsString().equals(name))
                    || method.findAll(VariableDeclarator.class).stream().anyMatch(v -> v.getNameAsString().equals(name)))) return Optional.empty();
            TypeDeclaration<?> owner = e.findAncestor(TypeDeclaration.class).orElse(null);
            if (owner != null) for (var field : owner.getFields()) if (field.isFinal()) for (var variable : field.getVariables())
                if (variable.getNameAsString().equals(name) && variable.getInitializer().isPresent()) return uriValue(variable.getInitializer().get(), seen, depth + 1);
        }
        return Optional.empty();
    }
    private static boolean shadowed(Expression expression) {
        Expression root = expression;
        while (root.isFieldAccessExpr()) root = root.asFieldAccessExpr().getScope();
        var method = expression.findAncestor(MethodDeclaration.class).orElse(null);
        TypeDeclaration<?> owner = expression.findAncestor(TypeDeclaration.class).orElse(null);
        return method != null && owner != null && receiver(root, method, owner).isPresent();
    }
    private static String httpMethod(Expression expression, Set<String> known) {
        if (shadowed(expression)) return "";
        Set<String> identities = new HashSet<>(known); identities.add("org.springframework.http.HttpMethod");
        if (expression.isFieldAccessExpr()) {
            var field = expression.asFieldAccessExpr();
            if (qualify(field, field.getScope().toString(), identities).equals("org.springframework.http.HttpMethod") && VERBS.contains(field.getNameAsString().toLowerCase(Locale.ROOT))) return field.getNameAsString();
        }
        if (expression.isNameExpr()) {
            String value = expression.asNameExpr().getNameAsString();
            if (VERBS.contains(value.toLowerCase(Locale.ROOT)) && expression.findCompilationUnit().orElseThrow().getImports().stream().anyMatch(i -> i.isStatic()
                    && (i.isAsterisk() && i.getNameAsString().equals("org.springframework.http.HttpMethod") || i.getNameAsString().equals("org.springframework.http.HttpMethod." + value)))) return value;
        }
        return "";
    }
}
