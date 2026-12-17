package io.traqen.javaindex;

import com.github.javaparser.ast.*;
import com.github.javaparser.ast.body.*;
import com.github.javaparser.ast.expr.*;
import com.github.javaparser.ast.type.*;
import java.util.*;
import java.util.regex.*;
import static io.traqen.javaindex.IndexDocument.object;

/** Additive syntax-only documentation pass. Never calls resolve(), reads files, or emits diagnostics. */
final class ApiDocExtractor {
    record Source(String name, String file, TypeDeclaration<?> type) { }
    private record Handler(Source source, MethodDeclaration method) { }
    private static final String WEB = "org.springframework.web.bind.annotation.";
    private static final String OAS = "io.swagger.v3.oas.annotations.";
    private static final Set<String> CONTAINERS = Set.of("CommonResult", "PageResult", "List", "Set", "Collection",
            "Iterable", "Optional", "ResponseEntity");
    private static final Set<String> SCALARS = Set.of("String", "Boolean", "Byte", "Short", "Integer", "Long", "Float",
            "Double", "Character", "Number", "Object", "Void", "BigDecimal", "BigInteger", "UUID", "Date", "LocalDate",
            "LocalTime", "LocalDateTime", "OffsetDateTime", "ZonedDateTime", "Instant", "Duration");
    private static final Pattern PERMISSION = Pattern.compile("@ss\\s*\\.\\s*hasPermission\\s*\\(\\s*(['\"])([^'\"]+)\\1\\s*\\)");
    private final SortedMap<String, Source> sources = new TreeMap<>();
    private final Set<String> duplicates = new HashSet<>();

    record Binding(String file, AnnotationExpr annotation) {}
    private Map<Parameter, Binding> inherited;

    static void enrich(Map<String, Object> document, List<Source> input) {
        enrich(document, input, Map.of());
    }

    static void enrich(Map<String, Object> document, List<Source> input, Map<Parameter, Binding> bindings) {
        ApiDocExtractor extractor = new ApiDocExtractor();
        extractor.inherited = bindings;
        for (Source source : input) {
            if (extractor.sources.putIfAbsent(source.name(), source) != null) extractor.duplicates.add(source.name());
        }
        extractor.apply(document);
    }

    @SuppressWarnings("unchecked")
    private void apply(Map<String, Object> document) {
        List<Map<String, Object>> nodes = (List<Map<String, Object>>) document.get("nodes");
        List<Map<String, Object>> edges = (List<Map<String, Object>>) document.get("edges");
        Map<String, Map<String, Object>> byId = new HashMap<>();
        nodes.forEach(node -> byId.put((String) node.get("id"), node));
        Map<String, List<Handler>> handlers = new HashMap<>();
        for (Map<String, Object> edge : edges) {
            if (!"handled_by".equals(edge.get("kind"))) continue;
            Map<String, Object> symbol = byId.get(edge.get("to"));
            if (symbol == null || !(symbol.get("className") instanceof String name)) continue;
            Source source = sources.get(name);
            if (source == null || duplicates.contains(name)) continue;
            Map<String, Object> evidence = (Map<String, Object>) symbol.get("evidence");
            if (evidence == null || !source.file().equals(evidence.get("file"))) continue;
            List<MethodDeclaration> matches = source.type().getMethods().stream()
                    .filter(method -> method.getNameAsString().equals(symbol.get("methodName"))
                            && method.getBegin().orElseThrow().line == ((Number) evidence.get("startLine")).intValue()
                            && method.getEnd().orElseThrow().line == ((Number) evidence.get("endLine")).intValue()).toList();
            if (matches.size() == 1) handlers.computeIfAbsent((String) edge.get("from"), k -> new ArrayList<>())
                    .add(new Handler(source, matches.get(0)));
        }
        for (Map<String, Object> node : nodes) {
            if (!"entrypoint".equals(node.get("kind")) || !"http".equals(node.get("protocol"))) continue;
            // A colliding route has no single truthful handler document; do not pick one arbitrarily.
            // The later call-chain pass has new AST objects and no interface bindings.
            if (inherited.isEmpty() && node.containsKey("interfaceHashes") && node.containsKey("apiDoc")) continue;
            node.remove("apiDoc");
            List<Handler> candidates = handlers.getOrDefault(node.get("id"), List.of()).stream().distinct().toList();
            if (candidates.size() == 1) node.put("apiDoc", document(candidates.get(0)));
        }
    }

    private Map<String, Object> document(Handler handler) {
        Source owner = handler.source();
        MethodDeclaration method = handler.method();
        Context context = new Context(owner);
        owner.type().getAnnotations().forEach(a -> context.evidence(owner, a));
        method.getAnnotations().forEach(a -> context.evidence(owner, a));
        int start = method.getType().getBegin().orElseThrow().line;
        int end = method.getBody().map(body -> body.getBegin().orElseThrow().line)
                .orElse(method.getEnd().orElseThrow().line);
        context.evidence(owner.file(), start, end);
        Map<String, Object> doc = object();
        AnnotationExpr operation = annotation(method.getAnnotations(), owner, OAS + "Operation");
        putText(doc, "summary", attr(operation, "summary"));
        putText(doc, "description", attr(operation, "description"));
        putText(doc, "group", attr(annotation(owner.type().getAnnotations(), owner, OAS + "tags.Tag"), "name"));
        AnnotationExpr authorize = annotation(method.getAnnotations(), owner, "org.springframework.security.access.prepost.PreAuthorize");
        if (authorize == null) authorize = annotation(owner.type().getAnnotations(), owner, "org.springframework.security.access.prepost.PreAuthorize");
        String expression = text(attr(authorize, "value"));
        SortedSet<String> permissions = new TreeSet<>();
        if (expression != null) {
            Matcher matcher = PERMISSION.matcher(expression);
            while (matcher.find()) permissions.add(matcher.group(2));
        }
        if (!permissions.isEmpty()) doc.put("permission", permissions.size() == 1 ? permissions.first() : new ArrayList<>(permissions));
        if (permitAll(method.getAnnotations(), owner) || (authorize == null && permitAll(owner.type().getAnnotations(), owner)))
            doc.put("permitAll", true);

        List<Map<String, Object>> parameters = new ArrayList<>();
        List<AnnotationExpr> methodParameters = parameterAnnotations(method.getAnnotations(), owner);
        for (Parameter parameter : method.getParameters()) {
            context.evidence(owner, parameter);
            AnnotationExpr body = annotation(parameter.getAnnotations(), owner, WEB + "RequestBody");
            Binding inheritedBinding = inherited.get(parameter);
            if (inheritedBinding != null) {
                var a = inheritedBinding.annotation();
                context.evidence(inheritedBinding.file(), a.getBegin().orElseThrow().line, a.getEnd().orElseThrow().line);
                if (a.getName().getIdentifier().equals("RequestBody")) body = a;
            }
            Type type = parameter.getType();
            if (body != null) {
                doc.put("requestBody", object("type", raw(type), "fields", context.fields(type, owner, Map.of(), 1, Set.of())));
                continue;
            }
            AnnotationExpr binding = null;
            String location = "query";
            for (String candidate : List.of("RequestParam", "PathVariable", "RequestHeader")) {
                AnnotationExpr found = annotation(parameter.getAnnotations(), owner, WEB + candidate);
                if (inheritedBinding != null && candidate.equals(inheritedBinding.annotation().getName().getIdentifier()))
                    found = inheritedBinding.annotation();
                if (found != null) {
                    binding = found;
                    location = candidate.equals("PathVariable") ? "path" : candidate.equals("RequestHeader") ? "header" : "query";
                    break;
                }
            }
            AnnotationExpr metadata = annotation(parameter.getAnnotations(), owner, OAS + "Parameter");
            String boundName = firstText(attr(binding, "name"), attr(binding, "value"));
            String name = boundName == null ? parameter.getNameAsString() : boundName;
            if (metadata == null) for (AnnotationExpr candidate : methodParameters) {
                if (name.equals(text(attr(candidate, "name")))) { metadata = candidate; break; }
            }
            if (boundName == null) {
                String documentedName = text(attr(metadata, "name"));
                if (documentedName != null && !documentedName.isEmpty()) name = documentedName;
            }
            if (binding == null && !simple(type, owner) && !framework(type, owner)) {
                List<Map<String, Object>> expanded = context.fields(type, owner, Map.of(), 1, Set.of());
                for (Map<String, Object> field : expanded) {
                    Map<String, Object> value = object("name", field.get("name"), "in", "query", "type", field.get("type"));
                    for (String key : List.of("required", "description", "example", "children", "truncated"))
                        if (field.containsKey(key)) value.put(key, field.get(key));
                    value.put("sourceType", raw(type));
                    parameters.add(value);
                }
                // Do not invent a scalar query name for an unparsed object or a servlet argument.
                continue;
            }
            if (binding == null && framework(type, owner) && !simple(type, owner)) continue;
            Map<String, Object> value = object("name", name, "in", location, "type", raw(type) + (parameter.isVarArgs() ? "..." : ""));
            Boolean required = bool(attr(binding, "required"));
            if (binding != null && required == null) required = true;
            if (text(attr(binding, "defaultValue")) != null) required = false;
            Boolean documentedRequired = bool(attr(metadata, "required"));
            if (documentedRequired != null) required = documentedRequired;
            if (validated(parameter.getAnnotations(), owner)) required = true;
            if (required != null) value.put("required", required);
            putText(value, "description", attr(metadata, "description"));
            putText(value, "example", attr(metadata, "example"));
            context.unknown(type, owner);
            parameters.add(value);
        }
        if (!parameters.isEmpty()) doc.put("parameters", parameters);
        Type result = method.getType();
        List<String> containers = new ArrayList<>();
        Type element = context.element(result, containers);
        Map<String, Object> response = object("type", raw(result), "dataType", raw(element), "container", containers,
                "fields", context.fields(element, owner, Map.of(), 1, Set.of()));
        doc.put("response", response);
        if (!context.unresolved.isEmpty()) doc.put("unresolved", new ArrayList<>(context.unresolved));
        doc.put("evidence", new ArrayList<>(context.evidence.values()));
        return doc;
    }

    private final class Context {
        private final Source handler;
        private final SortedSet<String> unresolved = new TreeSet<>();
        private final SortedMap<String, Map<String, Object>> evidence = new TreeMap<>();
        Context(Source handler) { this.handler = handler; }
        void evidence(Source source, Node node) {
            evidence(source.file(), node.getBegin().orElseThrow().line, node.getEnd().orElseThrow().line);
        }
        void evidence(String file, int start, int end) {
            Map<String, Object> value = object("file", file, "startLine", start, "endLine", end);
            evidence.put(IndexDocument.evidenceKey(value), value);
        }
        Type element(Type type, List<String> containers) {
            Type current = type;
            while (current instanceof ClassOrInterfaceType clazz && CONTAINERS.contains(clazz.getNameAsString())
                    && clazz.getTypeArguments().map(args -> args.size() == 1).orElse(false)) {
                if (containers != null) containers.add(clazz.getNameAsString());
                current = clazz.getTypeArguments().orElseThrow().get(0);
            }
            if (current instanceof ArrayType array) {
                if (containers != null) containers.add("Array");
                return element(array.getComponentType(), containers);
            }
            return current;
        }
        void unknown(Type type, Source owner) {
            if (type instanceof ArrayType array) { unknown(array.getComponentType(), owner); return; }
            if (type instanceof WildcardType wildcard) {
                wildcard.getExtendedType().ifPresent(t -> unknown(t, owner));
                wildcard.getSuperType().ifPresent(t -> unknown(t, owner));
                return;
            }
            if (!(type instanceof ClassOrInterfaceType clazz)) return;
            if (!CONTAINERS.contains(clazz.getNameAsString()) && !simple(type, owner) && !framework(type, owner)
                    && resolve(type, owner) == null && !typeVariable(clazz, owner)) unresolved.add(raw(type));
            clazz.getTypeArguments().ifPresent(args -> args.forEach(t -> unknown(t, owner)));
        }
        List<Map<String, Object>> fields(Type input, Source owner, Map<String, Type> bindings, int depth, Set<String> path) {
            Type type = substitute(input, bindings);
            unknown(type, owner);
            Type leaf = element(type, null);
            Source source = resolve(leaf, owner);
            if (source == null || simple(leaf, owner) || framework(leaf, owner) || path.contains(source.name())) return List.of();
            Set<String> next = new HashSet<>(path);
            next.add(source.name());
            Map<String, Type> local = bindings(source, leaf);
            LinkedHashMap<String, Map<String, Object>> result = new LinkedHashMap<>();
            // Parent type references prove inheritance; no getters, Lombok, reflection or method bodies are consulted.
            if (source.type() instanceof ClassOrInterfaceDeclaration declaration) {
                for (ClassOrInterfaceType parent : declaration.getExtendedTypes()) {
                    evidence(source, parent);
                    for (Map<String, Object> field : fields(parent, source, local, depth, next))
                        result.put((String) field.get("name"), field);
                }
            }
            for (FieldDeclaration field : source.type().getFields()) {
                if (field.isStatic()) continue;
                evidence(source, field);
                AnnotationExpr schema = annotation(field.getAnnotations(), source, OAS + "media.Schema");
                for (VariableDeclarator variable : field.getVariables()) {
                    Type fieldType = substitute(variable.getType(), local);
                    Map<String, Object> value = object("name", variable.getNameAsString(), "type", fieldType.toString());
                    Boolean required = bool(attr(schema, "required"));
                    Boolean mode = schemaRequiredMode(attr(schema, "requiredMode"), source);
                    if (mode != null) required = mode;
                    if (validated(field.getAnnotations(), source)) required = true;
                    if (required != null) value.put("required", required);
                    putText(value, "description", attr(schema, "description"));
                    putText(value, "example", attr(schema, "example"));
                    unknown(fieldType, source);
                    Type nested = element(fieldType, null);
                    Source target = resolve(nested, source);
                    if (target != null && !simple(nested, source) && !framework(nested, source)
                            && module(target.file()).equals(module(handler.file()))) {
                        if (depth >= 3 || next.contains(target.name())) value.put("truncated", true);
                        else {
                            List<Map<String, Object>> children = fields(fieldType, source, Map.of(), depth + 1, next);
                            if (!children.isEmpty()) value.put("children", children);
                        }
                    }
                    result.put(variable.getNameAsString(), value);
                }
            }
            return new ArrayList<>(result.values());
        }
    }

    private static Map<String, Type> bindings(Source source, Type type) {
        Map<String, Type> result = new HashMap<>();
        if (source.type() instanceof ClassOrInterfaceDeclaration declaration && type instanceof ClassOrInterfaceType clazz) {
            var parameters = declaration.getTypeParameters();
            var arguments = clazz.getTypeArguments().orElse(new NodeList<>());
            for (int i = 0; i < Math.min(parameters.size(), arguments.size()); i++)
                result.put(parameters.get(i).getNameAsString(), arguments.get(i));
        }
        return result;
    }
    private static Type substitute(Type type, Map<String, Type> bindings) {
        if (bindings.isEmpty()) return type;
        if (type instanceof ClassOrInterfaceType clazz) {
            if (clazz.getScope().isEmpty() && clazz.getTypeArguments().isEmpty() && bindings.containsKey(clazz.getNameAsString()))
                return bindings.get(clazz.getNameAsString());
            ClassOrInterfaceType result = clazz.clone();
            clazz.getTypeArguments().ifPresent(args -> {
                NodeList<Type> replacements = new NodeList<>();
                args.forEach(t -> replacements.add(substitute(t, bindings).clone()));
                result.setTypeArguments(replacements);
            });
            return result;
        }
        if (type instanceof ArrayType array) return new ArrayType(substitute(array.getComponentType(), bindings).clone());
        return type;
    }
    private Source resolve(Type type, Source owner) {
        if (!(type instanceof ClassOrInterfaceType clazz)) return null;
        String name = lexical(clazz.getNameWithScope(), owner);
        return duplicates.contains(name) ? null : sources.get(name);
    }
    private String lexical(String name, Source owner) {
        if (name.contains(".") && Character.isLowerCase(name.charAt(0))) return name;
        String first = name.contains(".") ? name.substring(0, name.indexOf('.')) : name;
        // Enclosing/member types and declarations in this unit shadow imports, not arbitrary package peers.
        CompilationUnit unit = owner.type().findCompilationUnit().orElseThrow();
        String packageName = unit.getPackageDeclaration().map(p -> p.getNameAsString()).orElse("");
        for (String enclosing = owner.name(); enclosing.length() > packageName.length();) {
            String candidate = enclosing + "." + name;
            if (sources.containsKey(candidate)) return candidate;
            int dot = enclosing.lastIndexOf('.');
            if (dot < 0) break;
            enclosing = enclosing.substring(0, dot);
        }
        String pkg = packageName.isEmpty() ? "" : packageName + ".";
        for (TypeDeclaration<?> declaration : unit.getTypes())
            if (declaration.getNameAsString().equals(first)) return pkg + name;
        List<String> explicit = unit.getImports().stream().filter(i -> !i.isAsterisk() && !i.isStatic()
                && i.getName().getIdentifier().equals(first)).map(i -> i.getNameAsString() + name.substring(first.length())).distinct().toList();
        if (explicit.size() == 1) return explicit.get(0);
        if (explicit.size() > 1) return "?" + name;
        if (sources.containsKey(pkg + name)) return pkg + name;
        List<String> wildcard = unit.getImports().stream().filter(i -> i.isAsterisk() && !i.isStatic())
                .map(i -> i.getNameAsString() + "." + name).filter(sources::containsKey).distinct().toList();
        if (wildcard.size() == 1) return wildcard.get(0);
        if (wildcard.size() > 1) return "?" + name;
        if (SCALARS.contains(name)) return "java.lang." + name;
        return pkg + name;
    }
    private boolean simple(Type type, Source owner) {
        if (type.isPrimitiveType() || type.isVoidType()) return true;
        if (!(type instanceof ClassOrInterfaceType clazz)) return false;
        String name = lexical(clazz.getNameWithScope(), owner);
        if (sources.containsKey(name)) return sources.get(name).type().isEnumDeclaration();
        return SCALARS.contains(clazz.getNameAsString()) && (name.startsWith("java.") || name.startsWith("javax."));
    }
    private boolean framework(Type type, Source owner) {
        if (!(type instanceof ClassOrInterfaceType clazz)) return false;
        String name = lexical(clazz.getNameWithScope(), owner);
        return name.startsWith("java.") || name.startsWith("javax.") || name.startsWith("jakarta.")
                || name.startsWith("org.springframework.") || name.startsWith("io.swagger.")
                || name.startsWith("com.fasterxml.jackson.") || name.startsWith("org.apache.");
    }
    private static boolean typeVariable(ClassOrInterfaceType type, Source owner) {
        return owner.type() instanceof ClassOrInterfaceDeclaration declaration && declaration.getTypeParameters().stream()
                .anyMatch(p -> p.getNameAsString().equals(type.getNameAsString()));
    }
    private AnnotationExpr annotation(List<AnnotationExpr> annotations, Source owner, String qualified) {
        List<AnnotationExpr> matches = annotations.stream().filter(a -> matches(a, owner, qualified)).toList();
        return matches.size() == 1 ? matches.get(0) : null;
    }
    private boolean matches(AnnotationExpr annotation, Source owner, String qualified) {
        String name = annotation.getNameAsString();
        if (name.equals(qualified)) return true;
        if (name.contains(".") || !name.equals(qualified.substring(qualified.lastIndexOf('.') + 1))) return false;
        // Unlike type lookup, absent library annotations may be identified by an unambiguous import.
        String local = lexical(name, owner);
        if (sources.containsKey(local)) return local.equals(qualified);
        CompilationUnit unit = owner.type().findCompilationUnit().orElseThrow();
        List<String> explicit = unit.getImports().stream().filter(i -> !i.isAsterisk() && !i.isStatic()
                && i.getName().getIdentifier().equals(name)).map(ImportDeclaration::getNameAsString).distinct().toList();
        if (!explicit.isEmpty()) return explicit.size() == 1 && explicit.get(0).equals(qualified);
        String pkg = qualified.substring(0, qualified.lastIndexOf('.'));
        List<String> stars = unit.getImports().stream().filter(i -> i.isAsterisk() && !i.isStatic())
                .map(ImportDeclaration::getNameAsString).distinct().toList();
        return stars.contains(pkg) && stars.stream().filter(p -> sources.containsKey(p + "." + name) || p.equals(pkg)).count() == 1;
    }
    private boolean permitAll(List<AnnotationExpr> annotations, Source owner) {
        return annotation(annotations, owner, "javax.annotation.security.PermitAll") != null
                || annotation(annotations, owner, "jakarta.annotation.security.PermitAll") != null;
    }
    private Boolean schemaRequiredMode(Expression expression, Source owner) {
        String enumType = OAS + "media.Schema.RequiredMode";
        String name;
        if (expression instanceof FieldAccessExpr access && lexical(access.getScope().toString(), owner).equals(enumType))
            name = access.getNameAsString();
        else if (expression instanceof NameExpr value) {
            name = value.getNameAsString();
            boolean imported = owner.type().findCompilationUnit().orElseThrow().getImports().stream()
                    .anyMatch(i -> i.isStatic() && (i.isAsterisk() ? i.getNameAsString().equals(enumType)
                            : i.getNameAsString().equals(enumType + "." + name)));
            if (!imported) return null;
        } else return null;
        // Avoid conditional-expression unboxing: AUTO and unknown modes mean no assertion.
        if (name.equals("REQUIRED")) return Boolean.TRUE;
        if (name.equals("NOT_REQUIRED")) return Boolean.FALSE;
        return null;
    }
    private boolean validated(List<AnnotationExpr> annotations, Source owner) {
        for (String prefix : List.of("javax.validation.constraints.", "jakarta.validation.constraints."))
            for (String name : List.of("NotNull", "NotEmpty", "NotBlank"))
                if (annotation(annotations, owner, prefix + name) != null) return true;
        return false;
    }
    private List<AnnotationExpr> parameterAnnotations(List<AnnotationExpr> annotations, Source owner) {
        List<AnnotationExpr> result = new ArrayList<>();
        AnnotationExpr direct = annotation(annotations, owner, OAS + "Parameter");
        if (direct != null) result.add(direct);
        AnnotationExpr multiple = annotation(annotations, owner, OAS + "Parameters");
        Expression value = attr(multiple, "value");
        List<Expression> values = value instanceof ArrayInitializerExpr array ? array.getValues() : value == null ? List.of() : List.of(value);
        for (Expression item : values) if (item instanceof AnnotationExpr nested && matches(nested, owner, OAS + "Parameter")) result.add(nested);
        return result;
    }
    private static Expression attr(AnnotationExpr annotation, String name) {
        if (annotation instanceof SingleMemberAnnotationExpr single && name.equals("value")) return single.getMemberValue();
        if (annotation instanceof NormalAnnotationExpr normal) {
            var values = normal.getPairs().stream().filter(p -> p.getNameAsString().equals(name)).toList();
            if (values.size() == 1) return values.get(0).getValue();
        }
        return null;
    }
    private static String text(Expression expression) {
        return expression instanceof StringLiteralExpr literal ? literal.asString() : null;
    }
    private static String firstText(Expression... expressions) {
        for (Expression expression : expressions) {
            String value = text(expression);
            if (value != null && !value.isEmpty()) return value;
        }
        return null;
    }
    private static Boolean bool(Expression expression) {
        return expression instanceof BooleanLiteralExpr literal ? literal.getValue() : null;
    }
    private static void putText(Map<String, Object> target, String name, Expression expression) {
        String value = text(expression);
        if (value != null && !value.isEmpty()) target.put(name, value);
    }
    private static String raw(Node node) { return node.getTokenRange().map(Object::toString).orElseGet(node::toString); }
    private static String module(String file) {
        int position = file.indexOf("src/main/java/");
        return position < 0 ? file : file.substring(0, position);
    }
}
