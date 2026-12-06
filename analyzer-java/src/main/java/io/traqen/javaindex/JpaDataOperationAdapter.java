package io.traqen.javaindex;

import com.github.javaparser.ast.*;
import com.github.javaparser.ast.body.*;
import com.github.javaparser.ast.expr.*;
import com.github.javaparser.ast.type.*;
import java.util.*;
import java.util.regex.*;
import static io.traqen.javaindex.IndexDocument.object;
import static io.traqen.javaindex.StaticSourceFacts.*;

/** Additive, source-only JPA/Spring Data adapter. No entity loading, ORM bootstrap or SQL invention. */
final class JpaDataOperationAdapter implements DataOperationAdapter {
    private static final Set<String> BASES = Set.of(
            "org.springframework.data.repository.Repository", "org.springframework.data.repository.CrudRepository",
            "org.springframework.data.repository.ListCrudRepository", "org.springframework.data.repository.PagingAndSortingRepository",
            "org.springframework.data.repository.ListPagingAndSortingRepository", "org.springframework.data.jpa.repository.JpaRepository");
    private static final String QUERY = "org.springframework.data.jpa.repository.Query";
    private static final Set<String> INHERITED = Set.of("save", "saveAndFlush", "saveAll", "saveAllAndFlush", "findById", "getById", "getOne", "getReferenceById",
            "findAll", "findAllById", "existsById", "count", "delete", "deleteById", "deleteAll", "deleteAllById", "deleteAllInBatch", "deleteAllByIdInBatch", "deleteInBatch");
    private record Entity(Source source, String table, Map<String, Object> metadata) { }
    private record Repository(Source source, String entity, String idType, String provider) { }
    private record Declared(Source source, MethodDeclaration method, Map<String, String> bindings) { }
    private record Column(String field, String name, boolean id) { }
    private final Context context;
    private final Map<String, Entity> entities = new TreeMap<>();
    private final Map<String, Repository> repositories = new TreeMap<>();
    private final Set<String> ambiguousOperations = new HashSet<>();
    private final List<Map<String, Object>> diagnostics;

    private JpaDataOperationAdapter(Context context, List<Map<String, Object>> diagnostics) { this.context = context; this.diagnostics = diagnostics; }
    @Override public String name() { return "spring-data-jpa"; }

    static void enrich(Map<String, Object> document, Context context) {
        var diagnostics = new ArrayList<>(maps(document.get("diagnostics")));
        var adapter = new JpaDataOperationAdapter(context, diagnostics);
        adapter.entities();
        // Critical compatibility boundary: do not reorder/serialize anything in non-JPA projects.
        if (adapter.entities.isEmpty() && diagnostics.equals(maps(document.get("diagnostics")))) return;
        for (Source source : context.sources().values()) if (source.ast().isClassOrInterfaceDeclaration() && source.ast().asClassOrInterfaceDeclaration().isInterface()) {
            var repo = adapter.repository(source, Map.of(), new HashSet<>());
            if (repo.isPresent() && adapter.entities.containsKey(repo.get().entity())) adapter.repositories.put(source.name(), repo.get());
        }
        Map<String, Map<String, Object>> nodes = new TreeMap<>();
        for (var n : maps(document.get("nodes"))) nodes.put((String) n.get("id"), n);
        var edges = new ArrayList<>(maps(document.get("edges")));
        for (Entity entity : adapter.entities.values()) {
            var table = nodes.computeIfAbsent(entity.table(), id -> object("id", id, "kind", "table", "name", id.substring(6),
                    "evidence", evidence(entity.source().file(), entity.source().ast())));
            var metadata = new ArrayList<>(maps(table.get("jpaEntities"))); metadata.add(entity.metadata()); table.put("jpaEntities", metadata);
        }
        // A declaration is a source symbol, never a fabricated framework node.
        for (Repository repo : adapter.repositories.values()) for (MethodDeclaration method : repo.source().ast().getMethods()) {
            if (method.getBody().isPresent()) continue;
            String id = adapter.symbol(repo.source(), method, Map.of());
            if (nodes.containsKey(id)) adapter.attach(nodes, edges, id, adapter.fact(repo, new Declared(repo.source(), method, Map.of()), null));
        }
        for (var callerNode : List.copyOf(nodes.values())) {
            if (!"symbol".equals(callerNode.get("kind")) || "test".equals(callerNode.get("sourceSet"))) continue;
            Source source = context.sources().get(callerNode.get("className"));
            if (source == null) continue;
            var at = map(callerNode.get("evidence"));
            MethodDeclaration method = source.ast().getMethods().stream().filter(m -> m.getNameAsString().equals(callerNode.get("methodName"))
                    && evidence(source.file(), m).equals(at)).findFirst().orElse(null);
            if (method == null || method.getBody().isEmpty()) continue;
            for (MethodCallExpr call : method.findAll(MethodCallExpr.class)) {
                if (call.findAncestor(MethodDeclaration.class).orElse(null) != method) continue;
                Repository repo = null;
                if (call.getScope().isEmpty() || call.getScope().get().isThisExpr()) repo = adapter.repositories.get(source.name());
                else {
                    Optional<Type> receiver = receiver(call.getScope().get(), method, source.ast());
                    if (receiver.isPresent()) repo = adapter.repositories.get(type(receiver.get(), call, context.sources().keySet(), Map.of()));
                }
                if (repo == null) continue;
                var declared = adapter.declared(repo.source(), call.getNameAsString(), call.getArguments().size(), Map.of(), new HashSet<>());
                // Multiple overloads are not selected by invocation arity alone.
                if (declared.size() > 1) { adapter.problem("JPA_REPOSITORY_AMBIGUOUS", "Repository overload cannot be selected statically", source.file(), call); continue; }
                String id;
                Map<String, Object> fact;
                if (declared.size() == 1) {
                    Declared d = declared.get(0);
                    if (d.method().getBody().isPresent()) continue; // its body is analyzed by the ordinary call graph
                    id = adapter.symbol(d.source(), d.method(), Map.of());
                    nodes.putIfAbsent(id, adapter.symbolNode(id, d.source(), d.method()));
                    fact = adapter.fact(repo, d, null);
                } else {
                    if (!INHERITED.contains(call.getNameAsString())) continue;
                    var access = new Access((String) callerNode.get("id"), repo.source().name(), repo.entity(), adapter.entities.get(repo.entity()).table(),
                            "unknown", source.file(), method, call, null, List.of());
                    var operation = adapter.operation(context, access, false);
                    if (operation.isEmpty()) continue;
                    id = operation.get().id(); fact = operation.get().fact(); nodes.putIfAbsent(id, operation.get().node());
                }
                adapter.attach(nodes, edges, id, fact);
                edge(edges, (String) callerNode.get("id"), id, "calls", evidence(source.file(), call), null);
                // Keep diagnostic and per-method provenance in sync, with an exact edge proof.
                var callEvidence = evidence(source.file(), call);
                String proof;
                try { proof = new com.fasterxml.jackson.databind.ObjectMapper().writeValueAsString(List.of(callerNode.get("id"), id, "calls")); }
                catch (java.io.IOException impossible) { throw new IllegalStateException(impossible); }
                var unresolvedItems = new ArrayList<>(maps(callerNode.get("unresolvedCalls")));
                for (var diagnostic : diagnostics) if ("CALL_UNRESOLVED".equals(diagnostic.get("code")) && callerNode.get("id").equals(diagnostic.get("sourceMethod"))) unresolvedItems.add(diagnostic);
                for (var unresolved : unresolvedItems) if (map(unresolved.get("evidence")).equals(callEvidence)) {
                    unresolved.put("filled", true); unresolved.put("category", "framework"); unresolved.put("edgeIds", List.of(proof));
                }
            }
        }
        sort(document, nodes, edges, diagnostics);
    }

    private Optional<AnnotationExpr> frameworkAnnotation(Node node, String fqn) {
        Set<String> known = new HashSet<>(context.sources().keySet()); known.add(fqn);
        return node instanceof com.github.javaparser.ast.nodeTypes.NodeWithAnnotations<?> annotated
                ? annotated.getAnnotations().stream().filter(a -> qualify(a, a.getNameAsString(), known).equals(fqn)).findFirst() : Optional.empty();
    }
    private Optional<AnnotationExpr> jpa(Node node, String name) {
        var jakarta = frameworkAnnotation(node, "jakarta.persistence." + name);
        return jakarta.isPresent() ? jakarta : frameworkAnnotation(node, "javax.persistence." + name);
    }
    static String snakeCase(String name) {
        return name.replaceAll("([A-Z]+)([A-Z][a-z])", "$1_$2").replaceAll("([a-z0-9])([A-Z])", "$1_$2").replace('.', '_').toLowerCase(Locale.ROOT);
    }
    private void entities() {
        for (Source source : context.sources().values()) {
            var entity = jpa(source.ast(), "Entity");
            if (entity.isEmpty() || jpa(source.ast(), "MappedSuperclass").isPresent() || jpa(source.ast(), "Embeddable").isPresent()) continue;
            String name = source.ast().getNameAsString();
            String naming = "spring-boot-default-snake-case";
            var table = jpa(source.ast(), "Table");
            var explicit = table.flatMap(a -> attribute(a, "name"));
            if (explicit.isPresent()) {
                var value = string(explicit.get());
                if (value.isEmpty()) { problem("JPA_TABLE_UNRESOLVED", "@Table name is not a static string; no table guessed", source.file(), table.orElseThrow()); continue; }
                if (!value.get().isBlank()) { name = value.get(); naming = "explicit-table-name"; }
            }
            if (!naming.equals("explicit-table-name")) {
                var logical = attribute(entity.get(), "name").flatMap(StaticSourceFacts::string);
                if (logical.isPresent() && !logical.get().isBlank()) name = logical.get();
                name = snakeCase(name);
            }
            var metadata = object("className", source.name(), "naming", naming, "evidence", evidence(source.file(), source.ast()), "relationships", new ArrayList<>());
            entities.put(source.name(), new Entity(source, "table:" + name, metadata));
        }
        for (Entity entity : entities.values()) {
            var relationships = new ArrayList<Map<String, Object>>();
            relationships(entity.source(), relationships, new HashSet<>());
            entity.metadata().put("relationships", relationships);
        }
    }
    private void relationships(Source source, List<Map<String, Object>> output, Set<String> seen) {
        if (!seen.add(source.name())) return;
        for (FieldDeclaration field : source.ast().getFields()) for (String kind : List.of("OneToOne", "OneToMany", "ManyToOne", "ManyToMany")) {
            var annotation = jpa(field, kind); if (annotation.isEmpty()) continue;
            for (VariableDeclarator variable : field.getVariables()) {
                Type target = variable.getType();
                if (target.isClassOrInterfaceType() && target.asClassOrInterfaceType().getTypeArguments().isPresent()) {
                    var args = target.asClassOrInterfaceType().getTypeArguments().get(); target = args.get(args.size() - 1);
                }
                String targetName = type(target, field, context.sources().keySet(), Map.of());
                var explicitTarget = attribute(annotation.get(), "targetEntity");
                if (explicitTarget.isPresent() && explicitTarget.get().isClassExpr()) targetName = type(explicitTarget.get().asClassExpr().getType(), field, context.sources().keySet(), Map.of());
                var relation = object("field", variable.getNameAsString(), "kind", kind, "targetEntity", targetName,
                        "evidence", evidence(source.file(), field));
                if (entities.containsKey(targetName)) relation.put("targetTable", entities.get(targetName).table());
                else problem("JPA_RELATION_UNRESOLVED", "Relationship target is not an established JPA entity: " + targetName, source.file(), field);
                attribute(annotation.get(), "mappedBy").flatMap(StaticSourceFacts::string).ifPresent(v -> relation.put("mappedBy", v));
                for (String join : List.of("JoinColumn", "JoinTable")) jpa(field, join).ifPresent(a -> {
                    // Exact annotation source preserves nested joinColumns/inverseJoinColumns too.
                    relation.put(Character.toLowerCase(join.charAt(0)) + join.substring(1), a.toString());
                });
                output.add(relation);
            }
        }
        for (Source parent : parents(source)) relationships(parent, output, seen);
    }
    private List<Source> parents(Source source) {
        if (!source.ast().isClassOrInterfaceDeclaration()) return List.of();
        return source.ast().asClassOrInterfaceDeclaration().getExtendedTypes().stream()
                .map(t -> context.sources().get(type(t, source.ast(), context.sources().keySet(), Map.of()))).filter(Objects::nonNull).toList();
    }
    private Optional<Repository> repository(Source source, Map<String, String> bindings, Set<String> seen) {
        if (!seen.add(source.name()) || !source.ast().isClassOrInterfaceDeclaration()) return Optional.empty();
        List<Repository> found = new ArrayList<>();
        Set<String> names = new HashSet<>(context.sources().keySet()); names.addAll(BASES);
        for (var parent : source.ast().asClassOrInterfaceDeclaration().getExtendedTypes()) {
            String name = qualify(parent, parent.getNameWithScope(), names);
            var args = parent.getTypeArguments().orElse(new NodeList<>());
            if (BASES.contains(name) && args.size() >= 2) {
                found.add(new Repository(source, type(args.get(0), parent, names, bindings), type(args.get(1), parent, names, bindings), name));
            } else if (context.sources().containsKey(name)) {
                Source next = context.sources().get(name);
                Map<String, String> nextBindings = new HashMap<>();
                var params = next.ast().asClassOrInterfaceDeclaration().getTypeParameters();
                for (int i = 0; i < Math.min(params.size(), args.size()); i++) nextBindings.put(params.get(i).getNameAsString(), type(args.get(i), parent, names, bindings));
                repository(next, nextBindings, new HashSet<>(seen)).ifPresent(r -> found.add(new Repository(source, r.entity(), r.idType(), r.provider())));
            }
        }
        if (found.stream().map(r -> r.entity() + "\0" + r.idType()).distinct().count() > 1) {
            problem("JPA_REPOSITORY_AMBIGUOUS", "Conflicting repository entity bindings", source.file(), source.ast()); return Optional.empty();
        }
        return found.stream().findFirst();
    }
    private List<Declared> declared(Source source, String name, int arity, Map<String, String> bindings, Set<String> seen) {
        if (!seen.add(source.name())) return List.of();
        var own = source.ast().getMethodsByName(name).stream().filter(m -> m.getParameters().size() == arity).map(m -> new Declared(source, m, bindings)).toList();
        if (!own.isEmpty()) return own;
        List<Declared> result = new ArrayList<>();
        if (source.ast().isClassOrInterfaceDeclaration()) for (var parent : source.ast().asClassOrInterfaceDeclaration().getExtendedTypes()) {
            Source next = context.sources().get(type(parent, parent, context.sources().keySet(), bindings));
            if (next == null) continue;
            var nextBindings = new HashMap<String, String>();
            var params = next.ast().asClassOrInterfaceDeclaration().getTypeParameters();
            var args = parent.getTypeArguments().orElse(new NodeList<>());
            for (int i = 0; i < Math.min(params.size(), args.size()); i++) nextBindings.put(params.get(i).getNameAsString(), type(args.get(i), parent, context.sources().keySet(), bindings));
            result.addAll(declared(next, name, arity, nextBindings, new HashSet<>(seen)));
        }
        return result;
    }
    private String symbol(Source source, MethodDeclaration method, Map<String, String> bindings) {
        List<String> params = method.getParameters().stream().map(p -> {
            String t = type(p.getType(), method, context.sources().keySet(), bindings);
            if (method.getTypeParameters().stream().anyMatch(v -> v.getNameAsString().equals(p.getTypeAsString()))
                    || source.ast().isClassOrInterfaceDeclaration() && source.ast().asClassOrInterfaceDeclaration().getTypeParameters().stream().anyMatch(v -> v.getNameAsString().equals(p.getTypeAsString()))) t = "java.lang.Object";
            return t + (p.isVarArgs() ? "[]" : "");
        }).toList();
        return "java:" + source.name() + "#" + method.getNameAsString() + "(" + String.join(",", params) + ")";
    }
    private Map<String, Object> symbolNode(String id, Source source, MethodDeclaration method) {
        String params = id.substring(id.indexOf('(') + 1, id.length() - 1);
        return object("id", id, "kind", "symbol", "symbolKind", "method", "className", source.name(), "methodName", method.getNameAsString(),
                "paramTypes", params.isEmpty() ? List.of() : List.of(params.split(",")), "evidence", evidence(source.file(), method));
    }
    private void columns(Source source, Map<String, Column> result, Set<String> seen) {
        if (source == null || !seen.add(source.name())) return;
        for (Source parent : parents(source)) columns(parent, result, seen);
        for (FieldDeclaration f : source.ast().getFields()) if (!f.isStatic() && !f.isTransient() && jpa(f, "Transient").isEmpty()) {
            if (List.of("OneToMany", "ManyToMany", "ManyToOne", "OneToOne", "Embedded").stream().anyMatch(k -> jpa(f, k).isPresent())) continue;
            for (VariableDeclarator v : f.getVariables()) {
                String column = jpa(f, "Column").flatMap(a -> attribute(a, "name")).flatMap(StaticSourceFacts::string).filter(s -> !s.isBlank()).orElse(snakeCase(v.getNameAsString()));
                result.put(v.getNameAsString(), new Column(v.getNameAsString(), column, jpa(f, "Id").isPresent() || jpa(f, "EmbeddedId").isPresent()));
            }
        }
    }
    private static String verb(String method) {
        if (method.startsWith("save")) return "upsert";
        if (method.matches("(?:delete|remove)(?:By.*|All.*)?")) return "delete";
        if (method.matches("count(?:By.*)?")) return "count";
        if (method.matches("exists(?:By.*)?")) return "exists";
        if (INHERITED.contains(method) || method.matches("(?:find|read|get|query|search|stream).*By.+")) return "select";
        return "unknown";
    }
    private static String operation(String verb) { return Set.of("select", "count", "exists").contains(verb) ? "read" : verb.equals("unknown") ? "unknown" : "write"; }
    @Override public Optional<Operation> operation(Context ignored, Access access, boolean declared) {
        Repository repo = repositories.get(access.owner());
        if (repo == null || declared) return Optional.empty();
        String name = access.call().getNameAsString(); int arity = access.call().getArguments().size();
        boolean jpa = repo.provider().equals("org.springframework.data.jpa.repository.JpaRepository");
        if (repo.provider().equals("org.springframework.data.repository.Repository")) return Optional.empty();
        if (!jpa && Set.of("saveAndFlush", "saveAllAndFlush", "getById", "getOne", "getReferenceById", "deleteAllInBatch", "deleteAllByIdInBatch", "deleteInBatch").contains(name)) return Optional.empty();
        List<String> params;
        if (Set.of("save", "saveAndFlush", "delete").contains(name) && arity == 1) params = List.of(repo.entity());
        else if (Set.of("findById", "existsById", "deleteById", "getById", "getOne", "getReferenceById").contains(name) && arity == 1) params = List.of(repo.idType());
        else if (Set.of("findAll", "count", "deleteAll", "deleteAllInBatch").contains(name) && arity == 0) params = List.of();
        else if (Set.of("saveAll", "saveAllAndFlush", "findAllById", "deleteAll", "deleteAllById", "deleteAllInBatch", "deleteAllByIdInBatch", "deleteInBatch").contains(name) && arity == 1) params = List.of("java.lang.Iterable");
        else if (name.equals("findAll") && arity == 1) {
                var scope = access.call().getArgument(0);
                var t = receiver(scope, access.method(), access.method().findAncestor(TypeDeclaration.class).orElseThrow());
                String known = t.map(v -> type(v, access.call(), Set.of("org.springframework.data.domain.Pageable", "org.springframework.data.domain.Sort"), Map.of())).orElse("");
                if (!Set.of("org.springframework.data.domain.Pageable", "org.springframework.data.domain.Sort").contains(known)) {
                    problem("JPA_REPOSITORY_AMBIGUOUS", "findAll overload (Sort/Pageable/specification) is not established", access.file(), access.call()); return Optional.empty();
                }
                params = List.of(known);
        } else return Optional.empty();
        String id = "dataop:" + access.owner() + "#" + name + "(" + String.join(",", params) + ")";
        var at = evidence(access.file(), access.call());
        var fact = baseFact(repo, name, "inherited", at);
        inheritedConditions(fact, repo, name);
        if (params.stream().anyMatch(t -> t.equals("org.springframework.data.domain.Pageable") || t.equals("org.springframework.data.domain.Sort"))) unknown(fact, "Pagination/sort parameters are not expanded");
        var node = object("id", id, "kind", "data_operation", "owner", access.owner(), "name", name, "declared", false,
                "provider", repo.provider(), "adapter", name(), "paramTypes", params, "evidence", at, "dataOperation", fact);
        return Optional.of(new Operation(id, node, fact));
    }
    private Map<String, Object> baseFact(Repository repo, String name, String style, Map<String, Object> at) {
        String verb = verb(name);
        return object("verb", verb, "operation", operation(verb), "table", entities.get(repo.entity()).table(), "entity", repo.entity(),
                "conditions", List.of(), "conditionsComplete", !verb.equals("unknown"), "style", style, "evidence", at);
    }
    private void inheritedConditions(Map<String, Object> fact, Repository repo, String name) {
        var columns = new TreeMap<String, Column>(); columns(context.sources().get(repo.entity()), columns, new HashSet<>());
        if (name.endsWith("ById") || Set.of("getOne", "getReferenceById").contains(name)) {
            var ids = columns.values().stream().filter(Column::id).toList();
            if (ids.size() == 1) fact.put("conditions", List.of(object("column", ids.get(0).name(), "field", ids.get(0).field(), "op", "=", "param", "id")));
            else unknown(fact, "Entity primary key columns are not established");
        }
        if (name.startsWith("save")) { fact.put("set", List.of(object("entity", true, "param", name.contains("All") ? "entities" : "entity"))); unknown(fact, "ORM chooses insert/update; lifecycle and cascade effects are not expanded"); }
        if (name.contains("AllById")) unknown(fact, "Batch id predicate is not expanded");
    }
    private Map<String, Object> fact(Repository repo, Declared declared, MethodCallExpr call) {
        var m = declared.method();
        var query = frameworkAnnotation(m, QUERY);
        if (query.isPresent()) return query(repo, declared.source(), m, query.get());
        var fact = baseFact(repo, m.getNameAsString(), "derived-name", evidence(declared.source().file(), m));
        if (m.getParameters().stream().anyMatch(p -> Set.of("Pageable", "Sort").contains(p.getTypeAsString().replaceAll(".*\\.", "")))) unknown(fact, "Pagination/sort parameters are not expanded");
        if (INHERITED.contains(m.getNameAsString())) { inheritedConditions(fact, repo, m.getNameAsString()); return fact; }
        if (fact.get("operation").equals("unknown")) { unknown(fact, "Unrecognized Spring Data method name"); return fact; }
        var fields = new TreeMap<String, Column>(); columns(context.sources().get(repo.entity()), fields, new HashSet<>());
        String name = m.getNameAsString(); int by = name.indexOf("By");
        if (by < 0) return fact;
        String predicate = name.substring(by + 2);
        if (predicate.contains("OrderBy")) { unknown(fact, "OrderBy is not expanded"); predicate = predicate.substring(0, predicate.indexOf("OrderBy")); }
        if (predicate.matches(".*Or[A-Z].*")) { unknown(fact, "Disjunctive derived query is not flattened"); return fact; }
        var conditions = new ArrayList<Map<String, Object>>(); int p = 0;
        var operators = new LinkedHashMap<String, String>();
        for (String pair : List.of("IsNotNull:is not null", "IsNull:is null", "StartingWith:starts with", "EndingWith:ends with", "Containing:contains", "GreaterThanEqual:>=", "LessThanEqual:<=", "GreaterThan:>", "LessThan:<", "NotIn:not in", "Between:between", "NotLike:not like", "Like:like", "Equals:=", "Is:=", "Not:!=", "In:in", "True:is true", "False:is false")) {
            int colon = pair.indexOf(':'); operators.put(pair.substring(0, colon), pair.substring(colon + 1));
        }
        for (String part : predicate.split("And(?=[A-Z])")) {
            String op = "=";
            if (part.endsWith("IgnoreCase")) { part = part.substring(0, part.length() - 10); unknown(fact, "IgnoreCase semantics are not expanded"); }
            // Prefer an exact property before interpreting suffixes such as 'In'.
            String field = Character.toLowerCase(part.charAt(0)) + part.substring(1);
            if (!fields.containsKey(field)) for (var operator : operators.entrySet()) if (part.endsWith(operator.getKey())) {
                part = part.substring(0, part.length() - operator.getKey().length()); op = operator.getValue();
                field = part.isEmpty() ? "" : Character.toLowerCase(part.charAt(0)) + part.substring(1); break;
            }
            Column column = fields.get(field);
            if (column == null) { unknown(fact, "Derived query property not established: " + field); continue; }
            var condition = object("column", column.name(), "field", field, "op", op);
            if (!op.startsWith("is ")) {
                if (p >= m.getParameters().size()) { unknown(fact, "Derived query parameter missing"); continue; }
                String param = m.getParameter(p++).getNameAsString();
                if (op.equals("between")) { if (p >= m.getParameters().size()) { unknown(fact, "Between requires two parameters"); continue; } param += "," + m.getParameter(p++).getNameAsString(); }
                condition.put("param", param);
            }
            conditions.add(condition);
        }
        fact.put("conditions", conditions); return fact;
    }
    private Map<String, Object> query(Repository repo, Source source, MethodDeclaration method, AnnotationExpr annotation) {
        var fact = baseFact(repo, method.getNameAsString(), "annotation-sql", evidence(source.file(), method));
        boolean nativeQuery = attribute(annotation, "nativeQuery").filter(e -> e.isBooleanLiteralExpr() && e.asBooleanLiteralExpr().getValue()).isPresent();
        var text = attribute(annotation, "value").flatMap(StaticSourceFacts::string);
        fact.put("conditionsComplete", false);
        if (text.isEmpty() || text.get().isBlank()) { unknown(fact, "@Query is not a static query string"); problem("JPA_QUERY_UNRESOLVED", "@Query text is not statically established", source.file(), annotation); fact.put("operation", "unknown"); return fact; }
        String query = text.get(); fact.put("query", query); fact.put("queryLanguage", nativeQuery ? "sql" : "jpql");
        if (nativeQuery) { fact.put("sql", query); fact.put("sqlSource", object("kind", "annotation", "evidence", evidence(source.file(), annotation))); }
        String first = query.stripLeading().split("\\s+", 2)[0].toLowerCase(Locale.ROOT);
        String verb = switch (first) { case "select", "from" -> "select"; case "update" -> "update"; case "delete" -> "delete"; case "insert" -> "insert"; default -> "unknown"; };
        fact.put("verb", verb); fact.put("operation", operation(verb));
        SortedSet<String> tables = new TreeSet<>(); boolean unresolved = verb.equals("unknown");
        // Ignore literals/comments: words inside query values are never table references.
        String scan = query.replaceAll("(?s)'(?:''|[^'])*'", "''").replaceAll("(?s)/\\*.*?\\*/", " ").replaceAll("--[^\\r\\n]*", " ");
        Map<String, Entity> aliases = new HashMap<>();
        Matcher matcher = Pattern.compile("(?i)\\b(?:from|join(?:\\s+fetch)?|update|into)\\s+([\\\"`]?[^\\W]+(?:[.$][\\w$]+)*[\\\"`]?)").matcher(scan);
        while (matcher.find()) {
            String token = matcher.group(1).replace("\\\"", "").replace("`", "");
            if (nativeQuery) tables.add("table:" + token);
            else {
                Entity target = null;
                int dot = token.indexOf('.');
                if (dot > 0 && aliases.containsKey(token.substring(0, dot))) {
                    Entity owner = aliases.get(token.substring(0, dot));
                    for (var relation : maps(owner.metadata().get("relationships"))) if (relation.get("field").equals(token.substring(dot + 1)))
                        target = entities.get(relation.get("targetEntity"));
                } else {
                    var matches = entities.values().stream().filter(e -> {
                        String logical = jpa(e.source().ast(), "Entity").flatMap(a -> attribute(a, "name")).flatMap(StaticSourceFacts::string).filter(s -> !s.isBlank()).orElse(e.source().ast().getNameAsString());
                        return token.equals(logical) || token.equals(e.source().name());
                    }).toList();
                    if (matches.size() == 1) target = matches.get(0);
                }
                if (target == null) unresolved = true;
                else {
                    tables.add(target.table());
                    Matcher alias = Pattern.compile("(?i)^\\s+(?:as\\s+)?([\\w$]+)").matcher(scan.substring(matcher.end()));
                    if (alias.find() && !Set.of("where", "join", "left", "right", "inner", "outer", "order", "group", "set", "on", "having").contains(alias.group(1).toLowerCase(Locale.ROOT))) aliases.put(alias.group(1), target);
                }
            }
        }
        // Comma joins, multiple statements and multi-table writes need a fuller SQL AST.
        Matcher from = Pattern.compile("(?i)\\bfrom\\s+(.+?)(?=\\b(?:where|group|having|order|union)\\b|$)").matcher(scan);
        while (from.find()) if (from.group(1).contains(",")) unresolved = true;
        if (scan.strip().replaceFirst(";\\s*$", "").contains(";") || operation(verb).equals("write") && tables.size() > 1) unresolved = true;
        if (query.contains("#{") || query.contains("${") || tables.isEmpty()) unresolved = true;
        fact.put("queryTables", new ArrayList<>(tables));
        if (!tables.isEmpty()) fact.put("table", tables.first());
        if (unresolved) { unknown(fact, "Query table/operation is not fully established; no access edge inferred"); problem("JPA_QUERY_UNRESOLVED", "Query table/operation is not fully established", source.file(), annotation); }
        else unknown(fact, "Query text retained verbatim; predicates are not expanded");
        // Internal marker removed before serialization.
        fact.put("_queryResolved", !unresolved); return fact;
    }
    private void attach(Map<String, Map<String, Object>> nodes, List<Map<String, Object>> edges, String id, Map<String, Object> raw) {
        var fact = new LinkedHashMap<>(raw); Object resolved = fact.remove("_queryResolved");
        if (ambiguousOperations.contains(id)) return;
        var prior = map(nodes.get(id).get("dataOperation"));
        if (!prior.isEmpty() && !Objects.equals(prior.get("entity"), fact.get("entity"))) {
            // One generic source declaration can serve several concrete repositories. Its
            // single symbol identity must not be assigned whichever entity was visited last.
            ambiguousOperations.add(id); nodes.get(id).remove("dataOperation");
            edges.removeIf(e -> id.equals(e.get("from")) && "accesses".equals(e.get("kind")));
            diagnostics.add(object("code", "JPA_REPOSITORY_AMBIGUOUS", "message", "Shared generic repository declaration has multiple entity bindings; no global table fact inferred", "evidence", fact.get("evidence")));
            return;
        }
        nodes.get(id).put("dataOperation", fact);
        List<String> tables;
        if (fact.containsKey("query") || fact.get("style").equals("annotation-sql")) {
            if (!Boolean.TRUE.equals(resolved)) return;
            tables = ((List<?>) fact.get("queryTables")).stream().map(Object::toString).toList();
        } else if (fact.get("operation").equals("unknown")) return;
        else tables = List.of((String) fact.get("table"));
        for (String table : tables) {
            nodes.putIfAbsent(table, object("id", table, "kind", "table", "name", table.substring(6), "evidence", fact.get("evidence")));
            edge(edges, id, table, "accesses", map(fact.get("evidence")), (String) fact.get("operation"));
        }
    }
    private static void unknown(Map<String, Object> fact, String reason) {
        fact.put("conditionsComplete", false); var reasons = new TreeSet<String>();
        if (fact.get("unresolved") instanceof List<?> values) values.forEach(v -> reasons.add(v.toString()));
        reasons.add(reason); fact.put("unresolved", new ArrayList<>(reasons));
    }
    private void problem(String code, String message, String file, Node at) { diagnostic(diagnostics, code, message, file, at); }
    @Override public Optional<Map<String, Object>> declaration(Context ignored, Source source, MethodDeclaration method, String entity, String table) {
        Repository repo = repositories.get(source.name());
        return repo == null ? Optional.empty() : Optional.of(fact(repo, new Declared(source, method, Map.of()), null));
    }
    @Override public Optional<Map<String, Object>> declaredSql(Context ignored, Source source, MethodDeclaration method) {
        Repository repo = repositories.get(source.name());
        return repo == null ? Optional.empty() : frameworkAnnotation(method, QUERY).map(a -> query(repo, source, method, a));
    }
}
