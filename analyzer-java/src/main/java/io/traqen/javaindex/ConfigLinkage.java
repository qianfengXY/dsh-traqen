package io.traqen.javaindex;

import com.github.javaparser.ast.*;
import com.github.javaparser.ast.body.*;
import com.github.javaparser.ast.expr.*;
import com.github.javaparser.ast.stmt.ReturnStmt;
import com.github.javaparser.resolution.declarations.ResolvedValueDeclaration;
import com.github.javaparser.resolution.types.ResolvedType;
import java.util.*;
import static io.traqen.javaindex.IndexDocument.object;

/** Post-pass: declarations and proven reads only. Never copies annotation text or configuration values. */
final class ConfigLinkage {
    record Source(String name, String file, TypeDeclaration<?> ast, Map<String, MethodDeclaration> emittedMethods) { }
    private record Reader(MethodDeclaration method, Map<String, Object> symbol) { }
    @FunctionalInterface interface AccessorProof { boolean generated(String owner, FieldDeclaration field, boolean getter); }
    private record Key(String key, boolean hasDefault) { }
    private record Binding(String owner, VariableDeclarator variable, String key, boolean dynamic, String child) { }
    private static final String VALUE = "org.springframework.beans.factory.annotation.Value";
    private static final String PROPS = "org.springframework.boot.context.properties.ConfigurationProperties";
    private static final Set<String> ENV = Set.of("org.springframework.core.env.Environment", "org.springframework.core.env.PropertyResolver");
    private final List<Source> sources;
    private final Map<String, Source> types = new TreeMap<>();
    private final ConfigFiles files;
    private final AccessorProof accessors;
    private final SortedMap<String, Map<String, Object>> configs = new TreeMap<>();
    private final SortedMap<String, Map<String, Object>> reads = new TreeMap<>();
    private final List<Map<String, Object>> diagnostics = new ArrayList<>();
    private final Map<VariableDeclarator, List<Key>> injected = new IdentityHashMap<>();
    private final Map<Parameter, List<Key>> parameters = new IdentityHashMap<>();
    private final List<Binding> bindings = new ArrayList<>();
    private final Set<String> bindingGetterNames = new HashSet<>();
    private final Set<String> propertyRoots = new HashSet<>();
    private final SortedMap<String, Reader> methods = new TreeMap<>();

    private ConfigLinkage(List<Source> sources, ConfigFiles files, AccessorProof accessors) {
        this.sources = sources; this.files = files; this.accessors = accessors;
        sources.forEach(s -> types.put(s.name, s));
    }
    static Map<String, Object> enrich(Map<String, Object> input, List<Source> sources, ConfigFiles files, AccessorProof accessors) {
        return new ConfigLinkage(sources, files, accessors).run(input);
    }
    private Map<String, Object> run(Map<String, Object> input) {
        for (Source source : sources) declarations(source);
        for (Binding binding : bindings) bindingGetterNames.add(getterName(binding.variable));
        List<Map<String, Object>> oldNodes = maps(input.get("nodes"));
        for (Map<String, Object> node : oldNodes) if ("symbol".equals(node.get("kind"))) {
            for (Source source : sources) {
                MethodDeclaration method = source.emittedMethods.get(node.get("id").toString());
                if (method != null) methods.put(node.get("id").toString(), new Reader(method, node));
            }
        }
        for (Reader reader : methods.values()) {
            MethodDeclaration method = reader.method;
            Map<String, Object> symbol = reader.symbol;
            Source source = owner(method);
            if (source == null) continue;
            for (Parameter parameter : method.getParameters()) if (parameters.containsKey(parameter))
                for (Key key : parameters.get(parameter)) read(symbol, key.key, evidence(source.file, parameter));
            for (Expression expression : method.findAll(Expression.class)) {
                if (expression.findAncestor(MethodDeclaration.class).orElse(null) != method || !sameLexicalBody(expression, method, source)) continue;
                if (expression instanceof NameExpr || expression instanceof FieldAccessExpr) fieldRead(source, symbol, expression);
                if (expression instanceof MethodCallExpr call) {
                    environment(source, symbol, call);
                    getter(source, symbol, call);
                }
            }
        }
        SortedMap<String, Map<String, Object>> nodes = new TreeMap<>();
        for (Map<String, Object> node : oldNodes) nodes.put(node.get("id").toString(), node);
        for (Map<String, Object> node : configs.values()) {
            node.put("definedIn", files.definitions(node.get("key").toString(), Boolean.TRUE.equals(node.get("dynamic"))));
            node.put("declarations", sorted(maps(node.get("declarations"))));
            nodes.put(node.get("id").toString(), node);
        }
        List<Map<String, Object>> edges = new ArrayList<>(maps(input.get("edges")));
        for (Map<String, Object> edge : reads.values()) {
            List<Map<String, Object>> evidence = sorted(maps(edge.remove("allEvidence")));
            edge.put("evidence", evidence.get(0));
            if (evidence.size() > 1) edge.put("evidences", evidence);
            edges.add(edge);
        }
        edges.sort(Comparator.comparing((Map<String, Object> e) -> e.get("from").toString())
                .thenComparing(e -> e.get("to").toString()).thenComparing(e -> e.get("kind").toString())
                .thenComparing(e -> Objects.toString(e.get("mocked"), "")));
        List<Map<String, Object>> allDiagnostics = new ArrayList<>(maps(input.get("diagnostics")));
        allDiagnostics.addAll(diagnostics); allDiagnostics.addAll(files.diagnostics());
        allDiagnostics.sort(Comparator.comparing((Map<String, Object> d) -> map(d.get("evidence")).get("file").toString())
                .thenComparingInt(d -> ((Number) map(d.get("evidence")).get("startLine")).intValue())
                .thenComparing(d -> d.get("code").toString()).thenComparing(d -> d.get("message").toString())
                .thenComparingInt(d -> ((Number) map(d.get("evidence")).get("endLine")).intValue())
                .thenComparing(d -> Objects.toString(d.get("expression"), "")).thenComparing(d -> Objects.toString(d.get("reason"), "")));
        Map<String, Object> output = new LinkedHashMap<>(input);
        Map<String, Object> source = new LinkedHashMap<>(map(input.get("source")));
        if (!files.files().isEmpty()) source.put("configFiles", files.files());
        output.put("source", source); output.put("nodes", new ArrayList<>(nodes.values())); output.put("edges", edges);
        output.put("diagnostics", new ArrayList<>(new LinkedHashSet<>(allDiagnostics)));
        return output;
    }
    private void declarations(Source source) {
        for (AnnotationExpr annotation : source.ast.findAll(AnnotationExpr.class)) {
            if (owner(annotation) != source) continue;
            if (CallChainAnalyzer.annotationMatches(annotation, VALUE)) value(source, annotation);
            else if (CallChainAnalyzer.annotationMatches(annotation, PROPS)) {
                if (annotation.getParentNode().orElse(null) != source.ast) {
                    diagnostic("CONFIG_PROPERTIES_UNSUPPORTED", "Only type-level property binding is supported.", source, annotation); continue;
                }
                Optional<String> prefix = stringMember(annotation, "prefix").or(() -> stringMember(annotation, "value"));
                if (prefix.isEmpty() || (!prefix.get().isEmpty() && !validKey(prefix.get()))) {
                    diagnostic("CONFIG_PROPERTIES_UNSUPPORTED", "Property prefix is not a supported literal key.", source, annotation); continue;
                }
                propertyRoots.add(source.name);
                expand(source, kebab(prefix.get()), new HashSet<>());
            } else {
                String simple = annotation.getName().getIdentifier();
                if (simple.startsWith("Nacos") || simple.startsWith("Apollo"))
                    diagnostic("CONFIG_ANNOTATION_UNSUPPORTED", "External configuration annotation is not modeled.", source, annotation);
            }
        }
    }
    private void value(Source source, AnnotationExpr annotation) {
        Optional<String> value = stringMember(annotation, "value");
        if (value.isEmpty()) { diagnostic("CONFIG_VALUE_UNSUPPORTED", "Configuration expression is not a string literal.", source, annotation); return; }
        List<Key> keys = placeholders(value.get(), source, annotation);
        for (Key key : keys) config(key.key, false, key.hasDefault, evidence(source.file, annotation));
        Node parent = annotation.getParentNode().orElse(null);
        if (parent instanceof FieldDeclaration field) {
            if (field.isStatic()) diagnostic("CONFIG_VALUE_UNSUPPORTED", "Static injected field retained as a declaration only.", source, field);
            else for (VariableDeclarator variable : field.getVariables()) injected.put(variable, keys);
        }
        else if (parent instanceof Parameter parameter) {
            parameters.put(parameter, keys);
            if (parameter.findAncestor(ConstructorDeclaration.class).isPresent()) {
                ConstructorDeclaration constructor = parameter.findAncestor(ConstructorDeclaration.class).orElseThrow();
                boolean assigned = false;
                for (AssignExpr assignment : constructor.findAll(AssignExpr.class)) {
                    if (!sameLexicalBody(assignment, constructor, source) || assignment.getOperator() != AssignExpr.Operator.ASSIGN
                            || !(assignment.getValue() instanceof NameExpr name) || !name.getNameAsString().equals(parameter.getNameAsString())) continue;
                    try { if (!name.resolve().isParameter() || name.resolve().asParameter().toAst().orElse(null) != parameter) continue; }
                    catch (RuntimeException | StackOverflowError failure) { continue; }
                    if (assignment.getTarget() instanceof FieldAccessExpr target && target.getScope() instanceof ThisExpr self && self.getTypeName().isEmpty()) {
                        for (FieldDeclaration field : source.ast.getFields()) for (VariableDeclarator variable : field.getVariables())
                            if (variable.getNameAsString().equals(target.getNameAsString())) { injected.put(variable, keys); assigned = true; }
                    }
                }
                if (!assigned) diagnostic("CONFIG_CONSTRUCTOR_DECLARATION_ONLY", "Constructor parameter retained as a declaration; no direct injected-field assignment is proven.", source, parameter);
            }
        } else diagnostic("CONFIG_VALUE_UNSUPPORTED", "Configuration annotation target is not modeled.", source, annotation);
    }
    private List<Key> placeholders(String value, Source source, Node at) {
        List<Key> keys = new ArrayList<>();
        boolean unsupported = value.contains("#{");
        for (int start = value.indexOf("${"); start >= 0; start = value.indexOf("${", start + 2)) {
            int depth = 1, end = start + 2, colon = -1;
            for (; end < value.length(); end++) {
                char c = value.charAt(end);
                if (c == '{') depth++;
                if (c == '}') { depth--; if (depth == 0) break; }
                if (c == ':' && depth == 1 && colon < 0) colon = end;
            }
            if (depth != 0) { unsupported = true; continue; }
            String key = value.substring(start + 2, colon < 0 ? end : colon);
            if (validKey(key)) keys.add(new Key(key, colon >= 0)); else unsupported = true;
        }
        if (keys.isEmpty() || unsupported) diagnostic("CONFIG_VALUE_PARTIAL", "Only deterministic placeholder keys are retained; remaining expression is not modeled.", source, at);
        return keys.stream().distinct().toList();
    }
    private void expand(Source source, String prefix, Set<String> ancestry) {
        if (!ancestry.add(source.name)) { diagnostic("CONFIG_PROPERTIES_CYCLE", "Recursive property type is not expanded.", source, source.ast); return; }
        for (FieldDeclaration field : source.ast.getFields()) {
            if (field.isStatic()) continue;
            for (VariableDeclarator variable : field.getVariables()) {
                String key = prefix.isEmpty() ? kebab(variable.getNameAsString()) : prefix + "." + kebab(variable.getNameAsString());
                ResolvedType type;
                try { type = variable.getType().resolve(); }
                catch (RuntimeException | StackOverflowError failure) { diagnostic("CONFIG_PROPERTY_TYPE_UNRESOLVED", "Property field type could not be established.", source, variable); continue; }
                String name = type.isReferenceType() ? type.asReferenceType().getQualifiedName() : "";
                Source nested = types.get(name);
                boolean dynamic = type.isArray() || collection(type);
                boolean getter = getterAvailable(source, field, variable);
                boolean setter = setterAvailable(source, field, variable);
                boolean mutableNested = nested != null && getter && variable.getInitializer().orElse(null) instanceof ObjectCreationExpr;
                if (field.isFinal() && !mutableNested || !field.isPublic() && !setter && !mutableNested) {
                    diagnostic("CONFIG_PROPERTY_NOT_BINDABLE", "No supported public field, setter or initialized nested getter proves binding.", source, variable); continue;
                }
                if (nested != null && !dynamic) {
                    bindings.add(new Binding(source.name, variable, key, false, nested.name));
                    expand(nested, key, new HashSet<>(ancestry));
                } else {
                    config(key, dynamic, false, evidence(source.file, field));
                    bindings.add(new Binding(source.name, variable, key, dynamic, null));
                }
            }
        }
    }
    private boolean collection(ResolvedType type) {
        if (!type.isReferenceType()) return false;
        Set<String> collection = Set.of("java.util.Collection", "java.lang.Iterable", "java.util.Map");
        if (collection.contains(type.asReferenceType().getQualifiedName())) return true;
        try { return type.asReferenceType().getAllAncestors().stream().anyMatch(t -> collection.contains(t.getQualifiedName())); }
        catch (RuntimeException | StackOverflowError failure) { return false; }
    }
    private boolean getterAvailable(Source source, FieldDeclaration field, VariableDeclarator variable) {
        return generated(source, field, variable, true) || source.ast.getMethods().stream().anyMatch(m -> getterField(source, m) == variable);
    }
    private boolean setterAvailable(Source source, FieldDeclaration field, VariableDeclarator variable) {
        if (field.isFinal()) return false;
        if (generated(source, field, variable, false)) return true;
        String setter = setterName(variable);
        return source.ast.getMethodsByName(setter).stream().anyMatch(m -> m.isPublic() && !m.isStatic() && m.getParameters().size() == 1
                && m.getParameter(0).getType().equals(variable.getType()));
    }
    private boolean generated(Source source, FieldDeclaration field, VariableDeclarator variable, boolean getter) {
        String name = getter ? getterName(variable) : setterName(variable);
        return !field.isStatic() && !variable.getNameAsString().startsWith("$")
                && accessors.generated(source.name, field, getter)
                && source.ast.getMethodsByName(name).stream().noneMatch(m -> m.getParameters().size() == (getter ? 0 : 1));
    }
    private boolean sameLexicalBody(Expression expression, Node method, Source source) {
        if (owner(expression) != source) return false;
        for (Node child = expression; child != method && child.getParentNode().isPresent(); child = child.getParentNode().orElseThrow()) {
            Node parent = child.getParentNode().orElseThrow();
            if (parent instanceof ObjectCreationExpr creation && creation.getAnonymousClassBody().isPresent()
                    && creation.getAnonymousClassBody().orElseThrow().contains(child)) return false;
        }
        return true;
    }
    private void fieldRead(Source source, Map<String, Object> symbol, Expression expression) {
        String name;
        if (expression instanceof FieldAccessExpr field) {
            name = field.getNameAsString();
            if (!(field.getScope() instanceof ThisExpr self) || self.getTypeName().isPresent()) {
                if (injected.keySet().stream().anyMatch(v -> v.getNameAsString().equals(name)))
                    diagnostic("CONFIG_FIELD_ACCESS_UNCERTAIN", "Only same-class this-field or unshadowed bare-field reads are modeled.", source, expression);
                return;
            }
        } else name = ((NameExpr) expression).getNameAsString();
        List<VariableDeclarator> candidates = source.ast.getFields().stream().flatMap(f -> f.getVariables().stream())
                .filter(v -> injected.containsKey(v) && v.getNameAsString().equals(name)).toList();
        if (writeOnly(expression)) return;
        if (candidates.isEmpty()) {
            if (injected.keySet().stream().anyMatch(v -> v.getNameAsString().equals(name))) {
                try {
                    ResolvedValueDeclaration resolved = expression instanceof NameExpr bare ? bare.resolve() : ((FieldAccessExpr) expression).resolve();
                    if (resolved.isField()) diagnostic("CONFIG_FIELD_ACCESS_UNCERTAIN", "Inherited injected-field reads are not modeled.", source, expression);
                } catch (RuntimeException | StackOverflowError ignored) { /* An unrelated local name does not establish a configuration read. */ }
            }
            return;
        }
        if (expression instanceof NameExpr) {
            try {
                ResolvedValueDeclaration resolved = ((NameExpr) expression).resolve();
                if (!resolved.isField()) { diagnostic("CONFIG_FIELD_SHADOWED", "Local declaration shadows an injected field; no field-read edge is inferred.", source, expression); return; }
                if (!resolved.asField().declaringType().getQualifiedName().equals(source.name)) return;
            } catch (RuntimeException | StackOverflowError failure) {
                diagnostic("CONFIG_FIELD_ACCESS_UNCERTAIN", "Bare field identity could not be proven.", source, expression); return;
            }
        }
        for (VariableDeclarator variable : candidates) for (Key key : injected.get(variable)) read(symbol, key.key, evidence(source.file, expression));
    }
    private static boolean writeOnly(Expression expression) {
        Node parent = expression.getParentNode().orElse(null);
        return parent instanceof AssignExpr a && a.getTarget() == expression && a.getOperator() == AssignExpr.Operator.ASSIGN;
    }
    private void environment(Source source, Map<String, Object> symbol, MethodCallExpr call) {
        if (!call.getNameAsString().equals("getProperty") || call.getArguments().isEmpty()) return;
        boolean receiverIsEnvironment = false;
        try { receiverIsEnvironment = call.getScope().isPresent() && environmentType(call.getScope().orElseThrow().calculateResolvedType()); }
        catch (RuntimeException | StackOverflowError ignored) { /* The resolved declaration may still prove identity. */ }
        try {
            var method = call.resolve();
            boolean identity = ENV.contains(method.declaringType().getQualifiedName()) || receiverIsEnvironment
                    || method.declaringType().getAllAncestors().stream().anyMatch(t -> ENV.contains(t.getQualifiedName()));
            if (!identity) return;
            int arity = method.getNumberOfParams();
            boolean signature = arity >= 1 && arity <= 3 && method.getParam(0).getType().erasure().describe().equals("java.lang.String");
            if (signature && arity >= 2) {
                String second = method.getParam(1).getType().erasure().describe();
                signature = arity == 2 && second.equals("java.lang.String") || second.equals("java.lang.Class");
            }
            if (signature && arity == 3) signature = method.getParam(2).getType().erasure().describe().equals("java.lang.Object");
            if (!signature) { diagnostic("CONFIG_ENV_SIGNATURE_UNSUPPORTED", "Environment method signature is not a supported property lookup.", source, call); return; }
        } catch (RuntimeException | StackOverflowError failure) {
            if (receiverIsEnvironment) diagnostic("CONFIG_ENV_CALL_UNRESOLVED", "Environment property lookup target could not be proven.", source, call);
            return;
        }
        if (!(call.getArgument(0) instanceof StringLiteralExpr literal) || !validKey(literal.asString())) {
            diagnostic("CONFIG_ENV_KEY_NON_LITERAL", "Environment key is not a supported string literal.", source, call); return;
        }
        String key = literal.asString();
        config(key, false, false, evidence(source.file, call)); read(symbol, key, evidence(source.file, call));
    }
    private boolean environmentType(ResolvedType type) {
        return type.isReferenceType() && (ENV.contains(type.asReferenceType().getQualifiedName())
                || type.asReferenceType().getAllAncestors().stream().anyMatch(t -> ENV.contains(t.getQualifiedName())));
    }
    private void getter(Source source, Map<String, Object> symbol, MethodCallExpr call) {
        // Both explicit and generated getter proofs require getterName(binding.variable).
        // Filter globally, not by lexical owner: aliases and inherited getters still need
        // the original receiver/target resolution below, including shadowing checks.
        if (!call.getArguments().isEmpty() || !bindingGetterNames.contains(call.getNameAsString())) return;
        Source receiver;
        try {
            String type = call.getScope().isPresent() ? call.getScope().orElseThrow().calculateResolvedType().asReferenceType().getQualifiedName() : source.name;
            receiver = types.get(type);
        } catch (RuntimeException | StackOverflowError failure) {
            receiver = nestedReceiver(call.getScope().orElse(null));
        }
        if (receiver == null) return;
        VariableDeclarator field = null;
        try {
            var target = call.resolve();
            Source declaring = types.get(target.declaringType().getQualifiedName());
            if (declaring != null) for (MethodDeclaration method : declaring.ast.getMethodsByName(call.getNameAsString()))
                if (method.getParameters().isEmpty()) { field = getterField(declaring, method); receiver = declaring; }
        } catch (RuntimeException | StackOverflowError ignored) { /* Generated getter requires the shared proof below. */ }
        if (field == null) for (FieldDeclaration candidate : receiver.ast.getFields()) for (VariableDeclarator variable : candidate.getVariables())
            if (getterName(variable).equals(call.getNameAsString()) && generated(receiver, candidate, variable, true)) field = variable;
        if (field == null) return;
        final VariableDeclarator targetField = field;
        List<Binding> matching = bindings.stream().filter(b -> b.variable == targetField && b.child == null).toList();
        Set<String> parentPrefixes = prefixes(call.getScope().orElse(null), source, 0);
        if (!matching.isEmpty() && parentPrefixes.isEmpty() && !propertyRoots.contains(receiver.name)) {
            diagnostic("CONFIG_GETTER_AMBIGUOUS", "Nested property receiver binding prefix could not be proven; no key is guessed.", source, call); return;
        }
        if (!parentPrefixes.isEmpty()) matching = matching.stream().filter(b -> parentPrefixes.stream().anyMatch(p -> b.key.startsWith(p + "."))).toList();
        Set<String> keys = new TreeSet<>(); matching.forEach(b -> keys.add(b.key));
        if (keys.size() > 1) { diagnostic("CONFIG_GETTER_AMBIGUOUS", "Nested property receiver has multiple binding prefixes; no key is guessed.", source, call); return; }
        for (String key : keys) read(symbol, key, evidence(source.file, call));
    }
    private Source nestedReceiver(Expression expression) {
        if (!(expression instanceof MethodCallExpr call) || !call.getArguments().isEmpty()) return null;
        Source owner = owner(call);
        Set<String> prefixes = prefixes(call, owner, 0);
        Set<String> names = new TreeSet<>();
        for (Binding binding : bindings) if (binding.child != null && prefixes.contains(binding.key)) names.add(binding.child);
        return names.size() == 1 ? types.get(names.iterator().next()) : null;
    }
    private Set<String> prefixes(Expression expression, Source source, int depth) {
        if (!(expression instanceof MethodCallExpr call) || depth > 32 || !call.getArguments().isEmpty()) return Set.of();
        Set<String> parents = prefixes(call.getScope().orElse(null), source, depth + 1);
        String type;
        try { type = call.getScope().isPresent() ? call.getScope().orElseThrow().calculateResolvedType().asReferenceType().getQualifiedName() : source.name; }
        catch (RuntimeException | StackOverflowError failure) {
            Set<String> names = new TreeSet<>();
            for (Binding binding : bindings) if (parents.contains(binding.key) && binding.child != null) names.add(binding.child);
            if (names.size() != 1) return Set.of(); type = names.iterator().next();
        }
        Source receiver = types.get(type);
        if (receiver == null) return Set.of();
        Set<String> result = new TreeSet<>();
        for (Binding binding : bindings) if (binding.child != null && binding.owner.equals(type) && getterName(binding.variable).equals(call.getNameAsString())) {
            FieldDeclaration declaration = (FieldDeclaration) binding.variable.getParentNode().orElseThrow();
            boolean proof = generated(receiver, declaration, binding.variable, true) || receiver.ast.getMethodsByName(call.getNameAsString()).stream().anyMatch(m -> getterField(receiver, m) == binding.variable);
            if (proof && (parents.isEmpty() || parents.stream().anyMatch(p -> binding.key.startsWith(p + ".")))) result.add(binding.key);
        }
        return result;
    }
    private VariableDeclarator getterField(Source source, MethodDeclaration method) {
        if (!method.isPublic() || method.isStatic() || !method.getParameters().isEmpty() || method.getBody().isEmpty()
                || method.getBody().orElseThrow().getStatements().size() != 1
                || !(method.getBody().orElseThrow().getStatement(0) instanceof ReturnStmt returned) || returned.getExpression().isEmpty()) return null;
        Expression value = returned.getExpression().orElseThrow();
        String name = value instanceof NameExpr n ? n.getNameAsString() : value instanceof FieldAccessExpr f && f.getScope() instanceof ThisExpr self && self.getTypeName().isEmpty() ? f.getNameAsString() : "";
        return source.ast.getFields().stream().flatMap(f -> f.getVariables().stream()).filter(v -> v.getNameAsString().equals(name)
                && getterName(v).equals(method.getNameAsString())).findFirst().orElse(null);
    }
    private static String getterName(VariableDeclarator variable) {
        String name = variable.getNameAsString();
        boolean bool = variable.getType().isPrimitiveType() && variable.getType().asString().equals("boolean");
        return bool ? name.startsWith("is") && name.length() > 2 && Character.isUpperCase(name.charAt(2)) ? name : "is" + cap(name) : "get" + cap(name);
    }
    private static String setterName(VariableDeclarator variable) {
        String name = variable.getNameAsString();
        boolean bool = variable.getType().isPrimitiveType() && variable.getType().asString().equals("boolean");
        return "set" + (bool && name.startsWith("is") && name.length() > 2 && Character.isUpperCase(name.charAt(2)) ? name.substring(2) : cap(name));
    }
    private static String cap(String name) { return Character.toUpperCase(name.charAt(0)) + name.substring(1); }
    static String kebab(String text) {
        return text.replaceAll("([A-Z]+)([A-Z][a-z])", "$1-$2").replaceAll("([a-z0-9])([A-Z])", "$1-$2").replace('_', '-').toLowerCase(Locale.ROOT);
    }
    private static boolean validKey(String key) { return key.matches("[A-Za-z0-9_][A-Za-z0-9_.\\-]*(?:\\[[0-9]+\\][A-Za-z0-9_.\\-]*)*"); }
    private static Optional<String> stringMember(AnnotationExpr annotation, String name) {
        Expression value = null;
        if (name.equals("value") && annotation instanceof SingleMemberAnnotationExpr single) value = single.getMemberValue();
        if (annotation instanceof NormalAnnotationExpr normal) for (MemberValuePair pair : normal.getPairs()) if (pair.getNameAsString().equals(name)) value = pair.getValue();
        return value instanceof StringLiteralExpr literal ? Optional.of(literal.asString()) : Optional.empty();
    }
    private Source owner(Node node) {
        TypeDeclaration<?> type = node.findAncestor(TypeDeclaration.class).orElse(null);
        for (Source source : sources) if (source.ast == type) return source;
        return null;
    }
    private void config(String key, boolean dynamic, boolean hasDefault, Map<String, Object> at) {
        Map<String, Object> node = configs.computeIfAbsent(key, k -> object("id", "config:" + key, "kind", "config", "key", key,
                "dynamic", dynamic, "definedIn", List.of(), "declarations", new ArrayList<Map<String, Object>>()));
        if (dynamic) node.put("dynamic", true);
        if (hasDefault) node.put("hasDefault", true);
        maps(node.get("declarations")).add(at);
    }
    private void read(Map<String, Object> symbol, String key, Map<String, Object> at) {
        if (!configs.containsKey(key)) return;
        String from = symbol.get("id").toString(), to = "config:" + key;
        Map<String, Object> edge = reads.computeIfAbsent(from + "\u0000" + to, k -> object("from", from, "to", to, "kind", "reads_config",
                "origin", "derived", "certainty", "certain", "allEvidence", new ArrayList<Map<String, Object>>()));
        maps(edge.get("allEvidence")).add(at);
    }
    private void diagnostic(String code, String message, Source source, Node at) { diagnostics.add(object("code", code, "message", message, "evidence", evidence(source.file, at))); }
    private static Map<String, Object> evidence(String file, Node node) { return object("file", file, "startLine", node.getBegin().orElseThrow().line, "endLine", node.getEnd().orElseThrow().line); }
    private static List<Map<String, Object>> sorted(List<Map<String, Object>> list) { return list.stream().distinct().sorted(Comparator.comparing(IndexDocument::evidenceKey)).toList(); }
    @SuppressWarnings("unchecked") private static List<Map<String, Object>> maps(Object value) { return (List<Map<String, Object>>) value; }
    @SuppressWarnings("unchecked") private static Map<String, Object> map(Object value) { return (Map<String, Object>) value; }
}
