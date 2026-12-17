package io.traqen.javaindex;

import com.github.javaparser.*;
import com.github.javaparser.ast.*;
import com.github.javaparser.ast.body.*;
import com.github.javaparser.ast.expr.*;
import com.github.javaparser.ast.nodeTypes.NodeWithTypeArguments;
import com.github.javaparser.ast.type.Type;
import com.github.javaparser.ast.type.ClassOrInterfaceType;
import java.io.IOException;
import java.nio.charset.StandardCharsets;
import java.nio.file.*;
import java.nio.file.attribute.BasicFileAttributes;
import java.util.*;
import static io.traqen.javaindex.IndexDocument.object;

/** Source-only HTTP annotation extractor. Deliberately does not use a symbol solver. */
public final class JavaHttpAnalyzer {
    private static final String WEB = "org.springframework.web.bind.annotation.";
    private static final String CONTROLLER = "org.springframework.stereotype.Controller";
    private static final Set<String> MAPPINGS = Set.of("RequestMapping", "GetMapping", "PostMapping", "PutMapping", "DeleteMapping", "PatchMapping");
    private static final Set<String> VERBS = Set.of("GET", "HEAD", "POST", "PUT", "PATCH", "DELETE", "OPTIONS", "TRACE");
    private final JavaParser parser = new JavaParser(new ParserConfiguration()
            .setLanguageLevel(ParserConfiguration.LanguageLevel.JAVA_21).setCharacterEncoding(StandardCharsets.UTF_8));
    private final SortedMap<String, Map<String, Object>> symbols = new TreeMap<>();
    private final Set<String> ambiguousSymbols = new HashSet<>();
    private final SortedMap<String, Entry> entries = new TreeMap<>();
    private final SortedMap<String, Map<String, Object>> edges = new TreeMap<>();
    private final List<Map<String, Object>> diagnostics = new ArrayList<>();
    private final List<ApiDocExtractor.Source> apiSources = new ArrayList<>();

    private final Map<String, String> controllerDefinitions = new HashMap<>();
    private final Set<String> declaredTypes = new HashSet<>();
    private final List<Runnable> pendingTypes = new ArrayList<>();
    private final Map<String, Owner> owners = new HashMap<>();
    private final Set<String> duplicates = new HashSet<>();
    private final Map<Parameter, ApiDocExtractor.Binding> bindings = new IdentityHashMap<>();
    private FrameworkRules rules = FrameworkRules.none();

    /** One invocation owns one analyzer instance; the static API prevents accidental state reuse. */
    public static Map<String, Object> analyze(Path repoRoot, List<String> scanRoots, String repo, String commit) throws IOException {
        return analyze(repoRoot, scanRoots, repo, commit, FrameworkRules.none());
    }

    public static Map<String, Object> analyze(Path repoRoot, List<String> scanRoots, String repo, String commit,
                                               FrameworkRules rules) throws IOException {
        JavaHttpAnalyzer analyzer = new JavaHttpAnalyzer();
        analyzer.rules = rules;
        return analyzer.run(repoRoot, scanRoots, repo, commit);
    }

    private Map<String, Object> run(Path repoRoot, List<String> scanRoots, String repo, String commit) throws IOException {
        Path root = repoRoot.toRealPath();
        SortedSet<String> roots = new TreeSet<>();
        SortedSet<Path> files = new TreeSet<>(Comparator.comparing(p -> relative(root, p)));
        if (scanRoots.isEmpty()) throw new IOException("At least one --scan-root is required");
        for (String supplied : scanRoots) {
            Path rel = Path.of(supplied);
            if (rel.isAbsolute() || rel.toString().isEmpty() || containsSegment(rel, ".."))
                throw new IOException("scan-root must be a repository-relative source directory");
            rel = rel.normalize();
            String name = rel.toString().replace('\\', '/');
            if (!name.matches("(?:.*/)?src/main/java(?:/.*)?") || containsForbidden(rel))
                throw new IOException("scan-root must be within src/main/java, excluding generated directories");
            Path dir = root.resolve(rel);
            rejectSymlinks(root, dir);
            if (!Files.isDirectory(dir, LinkOption.NOFOLLOW_LINKS)) throw new IOException("scan-root is not a directory: " + name);
            roots.add(name);
            Files.walkFileTree(dir, new SimpleFileVisitor<>() {
                @Override public FileVisitResult preVisitDirectory(Path p, BasicFileAttributes attrs) throws IOException {
                    if (containsForbidden(root.relativize(p))) throw new IOException("Forbidden directory in scan-root");
                    return FileVisitResult.CONTINUE;
                }
                @Override public FileVisitResult visitFile(Path p, BasicFileAttributes attrs) throws IOException {
                    if (attrs.isSymbolicLink()) throw new IOException("Symbolic links in source trees are not supported");
                    if (attrs.isRegularFile() && p.getFileName().toString().endsWith(".java")) files.add(p);
                    return FileVisitResult.CONTINUE;
                }
            });
        }
        for (Path file : files) scan(root, file);
        pendingTypes.forEach(Runnable::run);
        pendingTypes.clear();
        // Effective-route identity may merge declarations with different path provenance.
        // Retain all candidates, but never let whichever file was scanned first hide that conflict.
        for (Entry entry : entries.values()) if (entry.hasPathConflict()) {
            entry.certainty = "unresolved";
            edges.values().stream().filter(edge -> edge.get("from").equals(entry.id))
                    .forEach(edge -> edge.put("certainty", "unresolved"));
            diagnostic("ENTRYPOINT_PATH_CANDIDATES_CONFLICT",
                    "同一有效入口的声明路径或路径来源不一致；保留全部候选并将入口及相关边降为未解析。",
                    entry.declarations.get(entry.declarations.firstKey()));
        }
        List<Map<String, Object>> nodes = new ArrayList<>(symbols.values());
        entries.values().forEach(e -> nodes.add(e.json()));
        nodes.addAll(rules.nodes());
        diagnostics.addAll(rules.diagnostics());
        nodes.sort(Comparator.comparing(n -> (String) n.get("id")));
        // The prescribed diagnostic tuple ignores endLine; use it only after code/message as a tie breaker.
        diagnostics.sort(Comparator.comparing((Map<String, Object> d) -> (String) evidenceOf(d).get("file"))
                .thenComparingInt(d -> (Integer) evidenceOf(d).get("startLine"))
                .thenComparing(d -> (String) d.get("code"))
                .thenComparing(d -> (String) d.get("message"))
                .thenComparingInt(d -> (Integer) evidenceOf(d).get("endLine")));
        List<Map<String, Object>> uniqueDiagnostics = new ArrayList<>(new LinkedHashSet<>(diagnostics));
        Map<String, Object> document = IndexDocument.document(repo, commit, new ArrayList<>(roots), nodes, new ArrayList<>(edges.values()), uniqueDiagnostics);
        ApiDocExtractor.enrich(document, apiSources, bindings);
        return document;
    }

    private static boolean containsSegment(Path p, String segment) {
        for (Path part : p) if (part.toString().equals(segment)) return true;
        return false;
    }
    private static boolean containsForbidden(Path p) { return containsSegment(p, "target") || containsSegment(p, ".git"); }
    private static void rejectSymlinks(Path root, Path p) throws IOException {
        Path at = root;
        for (Path segment : root.relativize(p)) {
            at = at.resolve(segment);
            if (Files.isSymbolicLink(at)) throw new IOException("Symbolic links in scan-root are not supported");
        }
    }
    private static String relative(Path root, Path p) { return root.relativize(p).toString().replace('\\', '/'); }
    private static String raw(Node node) { return node.getTokenRange().map(Object::toString).orElseGet(node::toString); }
    private static Map<String, Object> evidence(String file, Node node) {
        return object("file", file, "startLine", node.getBegin().orElseThrow().line, "endLine", node.getEnd().orElseThrow().line);
    }
    @SuppressWarnings("unchecked")
    private static Map<String, Object> evidenceOf(Map<String, Object> value) { return (Map<String, Object>) value.get("evidence"); }
    private static String evidenceKey(Map<String, Object> e) { return IndexDocument.evidenceKey(e); }
    private void diagnostic(String code, String message, Map<String, Object> e) { diagnostics.add(object("code", code, "message", message, "evidence", e)); }

    private void scan(Path root, Path file) throws IOException {
        String name = relative(root, file);
        ParseResult<CompilationUnit> result = parser.parse(Files.readString(file, StandardCharsets.UTF_8));
        if (!result.isSuccessful() || result.getResult().isEmpty()) {
            ProgressEvents.parsed(file,null);
            for (Problem problem : result.getProblems()) {
                int line = problem.getLocation().flatMap(t -> t.getBegin().getRange()).map(r -> r.begin.line).orElse(1);
                diagnostic("JAVA_PARSE_ERROR", "Java 源码无法解析，未提取该文件。", object("file", name, "startLine", line, "endLine", line));
            }
            return;
        }
        CompilationUnit unit = result.getResult().orElseThrow();
        ProgressEvents.parsed(file,unit);
        Names names = new Names(unit);
        String pkg = unit.getPackageDeclaration().map(p -> p.getNameAsString() + ".").orElse("");
        for (TypeDeclaration<?> type : unit.getTypes()) {
            String id = pkg + type.getNameAsString();
            if (!declaredTypes.add(id)) controllerDefinitions.remove(id);
            else if (type instanceof AnnotationDeclaration && type.getAnnotations().stream()
                    .anyMatch(a -> names.exact(a, WEB + "RestController") || names.exact(a, CONTROLLER)))
                controllerDefinitions.put(id, name);
            register(new Owner(id, name, type, names));
            // Resolve only after all declarations (including duplicates) are known.
            pendingTypes.add(() -> scanType(type, id, name, names));
        }
        // Local classes have no stable source-qualified identity in this contract.
        for (TypeDeclaration<?> type : unit.findAll(TypeDeclaration.class)) {
            if (!(type.getParentNode().orElse(null) instanceof CompilationUnit)
                    && !(type.getParentNode().orElse(null) instanceof TypeDeclaration<?>)) {
                for (AnnotationExpr a : type.getAnnotations()) if (names.isController(a))
                    diagnostic("LOCAL_CONTROLLER_UNSUPPORTED", "局部控制器类不具有本版支持的稳定类名，未提取。", evidence(name, type));
            }
        }
    }

    private record Owner(String id, String file, TypeDeclaration<?> type, Names names) {
        String pkg() { return names.unit.getPackageDeclaration().map(p -> p.getNameAsString() + ".").orElse(""); }
    }
    private void register(Owner owner) {
        if (owners.putIfAbsent(owner.id, owner) != null) duplicates.add(owner.id);
        for (var member : owner.type.getMembers()) if (member instanceof TypeDeclaration<?> nested)
            register(new Owner(owner.id + "." + nested.getNameAsString(), owner.file, nested, owner.names));
    }

    // Only lexical identities: never search the project for a unique simple-name match.
    private String identity(String name, Owner context) {
        int dot = name.indexOf('.');
        String head = dot < 0 ? name : name.substring(0, dot);
        var imports = context.names.unit.getImports().stream().filter(i -> !i.isAsterisk()
                && i.getName().getIdentifier().equals(head)).toList();
        String local = context.pkg() + head;
        String id;
        if (!imports.isEmpty()) {
            if (imports.size() != 1 || imports.get(0).isStatic() || context.names.declared.contains(head)) return null;
            id = imports.get(0).getNameAsString() + name.substring(head.length());
        } else if (owners.containsKey(local)) {
            if (context.names.unit.findAll(TypeDeclaration.class).stream().anyMatch(t -> t.getNameAsString().equals(head)
                    && !(t.getParentNode().orElse(null) instanceof CompilationUnit))) return null;
            id = context.pkg() + name;
        } else if (context.names.declared.contains(head)) return null;
        else if (dot >= 0) id = name;
        else if (Set.of("String", "Integer", "Long", "Double", "Boolean", "Short", "Character", "Float", "Byte", "Object", "Number", "Void", "CharSequence").contains(name))
            id = "java.lang." + name;
        else return null;
        return duplicates.contains(id) ? null : id;
    }

    private String parameterType(Type type, Owner context, Map<String, String> variables) {
        if (type.isPrimitiveType()) return type.asString();
        if (type.isArrayType()) {
            String component = parameterType(type.asArrayType().getComponentType(), context, variables);
            return component == null ? null : component + "[]";
        }
        if (!type.isClassOrInterfaceType()) return null;
        String name = type.asClassOrInterfaceType().getNameWithScope();
        return variables.containsKey(name) ? variables.get(name) : identity(name, context);
    }

    private record Contract(Owner owner, Map<String, String> variables) {}
    private enum Match { YES, NO, UNKNOWN }
    private Match overrides(MethodDeclaration method, Owner impl, MethodDeclaration other, Contract contract) {
        if (!method.getName().equals(other.getName()) || method.getParameters().size() != other.getParameters().size()
                || other.isStatic() || other.isPrivate()) return Match.NO;
        if (!method.getTypeParameters().isEmpty() || !other.getTypeParameters().isEmpty()) return Match.UNKNOWN;
        boolean unknown = false;
        for (int i = 0; i < method.getParameters().size(); i++) {
            Parameter a = method.getParameter(i), b = other.getParameter(i);
            String left = parameterType(a.getType(), impl, Map.of());
            String right = parameterType(b.getType(), contract.owner, contract.variables);
            if (left == null || right == null) unknown = true;
            else if (!(left + (a.isVarArgs() ? "[]" : "")).equals(right + (b.isVarArgs() ? "[]" : ""))) return Match.NO;
        }
        return unknown ? Match.UNKNOWN : Match.YES;
    }

    private record Origin(Owner owner, AnnotationExpr annotation, Mapping mapping, MethodDeclaration method) {}
    private void ambiguous(Owner owner, Node where) {
        diagnostic("INTERFACE_MAPPING_AMBIGUOUS", "接口身份、覆盖关系或映射无法唯一确定，未合并该入口。", evidence(owner.file, where));
    }
    private static final Set<String> BINDINGS = Set.of("RequestBody", "PathVariable", "RequestParam", "RequestHeader");
    private static List<AnnotationExpr> bindings(Parameter p, Owner owner) {
        return p.getAnnotations().stream().filter(a -> BINDINGS.contains(a.getName().getIdentifier())
                && owner.names.matches(a, WEB + a.getName().getIdentifier())).toList();
    }
    private final class Interfaces {
        final Owner impl;
        final Map<String, Contract> contracts = new LinkedHashMap<>();
        final Set<String> visiting = new HashSet<>();
        final List<Origin> prefixes = new ArrayList<>();
        boolean incomplete;
        Interfaces(Owner impl, boolean needPrefix) {
            this.impl = impl;
            if (!(impl.type instanceof ClassOrInterfaceDeclaration c) || c.getImplementedTypes().isEmpty()) return;
            if (duplicates.contains(impl.id)) incomplete = true;
            for (var ref : c.getImplementedTypes()) visit(ref, new Contract(impl, Map.of()));
            if (needPrefix) for (Contract contract : contracts.values()) {
                Owner o = contract.owner;
                for (var a : o.type.getAnnotations()) if (MAPPINGS.contains(a.getName().getIdentifier())) {
                    if (o.names.matches(a, WEB + "RequestMapping")) prefixes.add(new Origin(o, a, mapping(a, o.file, o.names), null));
                    else if (o.names.ambiguous(a) || o.names.matches(a, WEB + a.getName().getIdentifier())) incomplete = true;
                }
            }
            if (conflict(prefixes)) incomplete = true;
            if (incomplete) ambiguous(impl, impl.type);
        }
        void visit(ClassOrInterfaceType ref, Contract from) {
            String id = identity(ref.getNameWithScope(), from.owner);
            Owner o = owners.get(id);
            if (o == null || !(o.type instanceof ClassOrInterfaceDeclaration c) || !c.isInterface()
                    || (!c.isPublic() && !o.pkg().equals(from.owner.pkg())) || visiting.contains(id) || visiting.size() >= 128) {
                incomplete = true;
                return;
            }
            var args = ref.getTypeArguments().orElseGet(NodeList::new);
            if (args.size() != c.getTypeParameters().size()) { incomplete = true; return; }
            Map<String, String> variables = new HashMap<>();
            for (int i = 0; i < args.size(); i++) variables.put(c.getTypeParameter(i).getNameAsString(),
                    parameterType(args.get(i), from.owner, from.variables));
            Contract next = new Contract(o, variables);
            Contract prior = contracts.putIfAbsent(id, next);
            if (prior != null) { if (!prior.variables.equals(variables)) incomplete = true; return; }
            visiting.add(id);
            for (var parent : c.getExtendedTypes()) visit(parent, next);
            visiting.remove(id);
        }
        boolean conflict(List<Origin> origins) {
            if (origins.isEmpty()) return false;
            Mapping first = origins.get(0).mapping;
            return origins.stream().anyMatch(o -> !first.equals(o.mapping) || !o.mapping.safe
                    || o.mapping.paths.stream().anyMatch(p -> !p.resolved));
        }
        boolean collect(MethodDeclaration method, List<Origin> inherited, List<Origin> parameters, boolean local) {
            // Spring can invoke interface defaults; without a concrete implementation
            // declaration there is no implementation anchor in this source contract.
            if (incomplete || !method.isPublic() || method.isStatic() || method.getBody().isEmpty()) return true;
            Map<Parameter, ApiDocExtractor.Binding> found = new IdentityHashMap<>();
            for (Contract contract : contracts.values()) {
                Owner o = contract.owner;
                for (MethodDeclaration candidate : o.type.getMethodsByName(method.getNameAsString())) {
                    Match match = overrides(method, impl, candidate, contract);
                    if (match == Match.NO) continue;
                    if (!local) {
                        var mappings = mappings(candidate.getAnnotations(), o.file, o.names);
                        if (mappings.size() > 1 || candidate.getAnnotations().stream().anyMatch(a -> MAPPINGS.contains(a.getName().getIdentifier())
                                && !mappings.contains(a) && o.names.ambiguous(a))) return false;
                        for (var a : mappings) {
                            if (match == Match.UNKNOWN) return false;
                            inherited.add(new Origin(o, a, mapping(a, o.file, o.names), candidate));
                        }
                    }
                    for (int i = 0; i < method.getParameters().size(); i++) {
                        Parameter p = method.getParameter(i);
                        if (!bindings(p, impl).isEmpty()) continue;
                        for (var a : bindings(candidate.getParameter(i), o)) {
                            if (match == Match.UNKNOWN) return false;
                            parameters.add(new Origin(o, a, null, candidate));
                            var previous = found.putIfAbsent(p, new ApiDocExtractor.Binding(o.file, a));
                            if (previous != null && !previous.annotation().equals(a)) return false;
                        }
                    }
                }
            }
            if (conflict(inherited)) return false;
            bindings.putAll(found);
            return true;
        }
    }

    private void scanType(TypeDeclaration<?> type, String className, String file, Names names) {
        apiSources.add(new ApiDocExtractor.Source(className, file, type));
        String packageName = type.findCompilationUnit().flatMap(CompilationUnit::getPackageDeclaration)
                .map(p -> p.getNameAsString()).orElse("");
        Set<String> controllerAnnotations = rules.controllerAnnotations(packageName, controllerDefinitions);
        controllerAnnotations.removeIf(id -> type.getAnnotations().stream().noneMatch(a -> names.exact(a, id)));
        boolean controller = !controllerAnnotations.isEmpty();
        for (AnnotationExpr a : type.getAnnotations()) {
            if (names.isController(a)) controller = true;
            else if (Set.of("Controller", "RestController").contains(a.getName().getIdentifier()) && names.ambiguous(a))
                diagnostic("ANNOTATION_IDENTITY_UNRESOLVED", "无法仅凭源码导入确定控制器注解身份，未将其作为控制器。", evidence(file, a));
        }
        if (controller && !(type instanceof ClassOrInterfaceDeclaration api && api.isInterface())) {
            for (AnnotationExpr a : type.getAnnotations()) {
                if (names.matches(a, WEB + "RestController")) controllerAnnotations.add(WEB + "RestController");
                if (names.matches(a, CONTROLLER)) controllerAnnotations.add(CONTROLLER);
            }
            List<AnnotationExpr> classMappings = mappings(type.getAnnotations(), file, names);
            boolean unknownClassAnnotation = type.getAnnotations().stream()
                    .filter(a -> controllerAnnotations.stream().noneMatch(id -> names.matches(a, id)) && !MAPPINGS.contains(a.getName().getIdentifier()))
                    .anyMatch(names::customAnnotation);
            List<Mapping> bases = new ArrayList<>();
            boolean invalidClass = false;
            for (AnnotationExpr a : classMappings) {
                if (!a.getName().getIdentifier().equals("RequestMapping")) {
                    invalidClass = true;
                    diagnostic("CLASS_COMPOSED_MAPPING_UNSUPPORTED", "类级仅支持 RequestMapping；候选方法降为未解析。", evidence(file, a));
                } else bases.add(mapping(a, file, names));
            }
            if (bases.isEmpty()) bases.add(Mapping.empty());
            if (classMappings.size() > 1) diagnostic("MULTIPLE_CLASS_MAPPINGS", "同一类存在多个映射注解，保留全部候选但不判定运行时选择。", evidence(file, type));
            Owner impl = new Owner(className, file, type, names);
            Interfaces interfaces = new Interfaces(impl, classMappings.isEmpty());
            if (!interfaces.prefixes.isEmpty()) bases = List.of(interfaces.prefixes.get(0).mapping);
            boolean inheritance = type instanceof ClassOrInterfaceDeclaration c && !c.getExtendedTypes().isEmpty();
            if (inheritance)
                diagnostic("INHERITANCE_NOT_ANALYZED", "不提取父类继承的映射，候选边降为未解析。", evidence(file, type));
            for (BodyDeclaration<?> member : type.getMembers()) if (member instanceof MethodDeclaration method) {
                List<AnnotationExpr> annotations = mappings(method.getAnnotations(), file, names);
                if (interfaces.incomplete && (classMappings.isEmpty() || annotations.isEmpty())) continue;
                List<Origin> inherited = new ArrayList<>();
                List<Origin> parameters = new ArrayList<>();
                if (!interfaces.collect(method, inherited, parameters, !annotations.isEmpty())) { ambiguous(impl, method); continue; }
                if (annotations.isEmpty() && inherited.isEmpty()) continue;
                if (!inherited.isEmpty()) annotations = List.of(inherited.get(0).annotation);
                List<Origin> origins = new ArrayList<>(interfaces.prefixes);
                origins.addAll(inherited);
                origins.addAll(parameters);
                if (!origins.isEmpty() && (classMappings.size() > 1 || annotations.size() > 1 || invalidClass
                        || type.getAnnotations().stream().anyMatch(a -> unresolvedMapping(a, names))
                        || method.getAnnotations().stream().anyMatch(a -> unresolvedMapping(a, names)))) {
                    ambiguous(impl, method); continue;
                }
                if (annotations.size() > 1) diagnostic("MULTIPLE_METHOD_MAPPINGS", "同一方法存在多个映射注解，保留全部候选但不判定运行时选择。", evidence(file, method));
                List<String> params = method.getParameters().stream().map(p -> erased(p.getType()) + (p.isVarArgs() ? "..." : "")).toList();
                String id = "java:" + className + "#" + method.getNameAsString() + "(" + String.join(",", params) + ")";
                Map<String, Object> symbol = object("id", id, "kind", "symbol", "symbolKind", "method", "className", className,
                        "methodName", method.getNameAsString(), "paramTypes", params, "evidence", evidence(file, method));
                if (symbols.containsKey(id) && !symbols.get(id).equals(symbol)) {
                    diagnostic("SYMBOL_ID_COLLISION", "泛型擦除后方法 ID 重复，保留最早声明且候选边降为未解析。", evidence(file, method));
                    ambiguousSymbols.add(id);
                    // Retroactive symbol ambiguity affects prior entrypoints, not only their edges.
                    edges.values().stream().filter(e -> e.get("to").equals(id)).forEach(e -> {
                        e.put("certainty", "unresolved");
                        entries.get((String) e.get("from")).certainty = "unresolved";
                    });
                }
                boolean collision = ambiguousSymbols.contains(id);
                symbols.putIfAbsent(id, symbol);
                for (AnnotationExpr annotation : annotations) {
                    Mapping local = inherited.isEmpty() ? mapping(annotation, file, names) : inherited.get(0).mapping;
                    for (Mapping base : bases) {
                        List<String> verbs = local.methodsSpecified ? local.verbs : base.verbs;
                        boolean safe = base.safe && local.safe && !invalidClass && !inheritance && !unknownClassAnnotation
                                && classMappings.size() <= 1 && annotations.size() == 1 && !collision;
                        for (PathPart a : base.paths) for (PathPart b : local.paths) for (String verb : verbs)
                            addEntry(verb, a, b, id, evidence(inherited.isEmpty() ? file : inherited.get(0).owner.file, annotation),
                                    safe, packageName, controllerAnnotations, origins, method, file);
                    }
                }
            }
        }
        for (BodyDeclaration<?> member : type.getMembers()) if (member instanceof TypeDeclaration<?> child)
            scanType(child, className + "." + child.getNameAsString(), file, names);
    }

    private static boolean unresolvedMapping(AnnotationExpr a, Names names) {
        String name = a.getName().getIdentifier();
        return MAPPINGS.contains(name) && !names.matches(a, WEB + name) && names.ambiguous(a);
    }

    private List<AnnotationExpr> mappings(List<AnnotationExpr> annotations, String file, Names names) {
        List<AnnotationExpr> result = new ArrayList<>();
        for (AnnotationExpr a : annotations) {
            String shortName = a.getName().getIdentifier();
            if (MAPPINGS.contains(shortName)) {
                if (names.matches(a, WEB + shortName)) result.add(a);
                else if (names.ambiguous(a)) diagnostic("ANNOTATION_IDENTITY_UNRESOLVED", "无法仅凭源码导入确定映射注解身份，未提取该映射。", evidence(file, a));
            } else if (!names.isController(a) && names.customAnnotation(a)) {
                diagnostic("CUSTOM_ANNOTATION_NOT_ANALYZED", "不展开非标准注解的元注解；如其声明 HTTP 映射，本版无法提取：" + a.getNameAsString(), evidence(file, a));
            }
        }
        return result;
    }

    private static String erased(Type type) {
        Type copy = type.clone();
        copy.walk(n -> {
            if (n instanceof NodeWithTypeArguments<?> t) t.removeTypeArguments();
            if (n instanceof Type t) t.getAnnotations().clear();
        });
        return copy.toString();
    }

    private Mapping mapping(AnnotationExpr annotation, String file, Names names) {
        Map<String, Object> e = evidence(file, annotation);
        Map<String, Expression> attrs = new LinkedHashMap<>();
        boolean safe = true;
        if (annotation instanceof SingleMemberAnnotationExpr a) attrs.put("value", a.getMemberValue());
        if (annotation instanceof NormalAnnotationExpr a) for (MemberValuePair pair : a.getPairs()) {
            if (attrs.putIfAbsent(pair.getNameAsString(), pair.getValue()) != null) {
                safe = false;
                diagnostic("DUPLICATE_MAPPING_ATTRIBUTE", "映射属性重复；不判定运行时行为。", e);
            }
        }
        for (String key : attrs.keySet()) {
            if (Set.of("params", "headers", "consumes", "produces").contains(key)) {
                safe = false;
                diagnostic("MAPPING_CONDITION_NOT_MODELED", "本版不建模映射条件 " + key + "，候选边降为未解析。", e);
            } else if (!Set.of("value", "path", "method", "name").contains(key)) {
                safe = false;
                diagnostic("UNKNOWN_MAPPING_ATTRIBUTE", "无法识别映射属性 " + key + "，候选边降为未解析。", e);
            }
        }
        List<PathPart> paths = new ArrayList<>();
        for (String key : List.of("value", "path")) if (attrs.containsKey(key)) {
            for (Expression expr : elements(attrs.get(key))) {
                boolean resolved = expr instanceof StringLiteralExpr;
                String value = resolved ? ((StringLiteralExpr) expr).asString() : raw(expr);
                if (resolved && (value.contains("${") || value.contains("#{"))) resolved = false;
                if (!resolved) {
                    value = raw(expr);
                    diagnostic("PATH_EXPRESSION_UNRESOLVED", "路径不是可直接使用的字符串字面量，不求值：" + value, evidence(file, expr));
                }
                paths.add(new PathPart(value, raw(expr), resolved));
            }
        }
        if (paths.isEmpty()) paths.add(PathPart.empty());
        if (attrs.containsKey("value") && attrs.containsKey("path")) {
            safe = false;
            diagnostic("MAPPING_ALIASES_CONFLICT", "value 与 path 同时出现，不猜测别名校验结果，保留全部候选。", e);
        }
        String shortName = annotation.getName().getIdentifier();
        boolean methodsSpecified = !shortName.equals("RequestMapping") || attrs.containsKey("method");
        List<String> verbs = new ArrayList<>();
        if (!shortName.equals("RequestMapping")) {
            verbs.add(shortName.substring(0, shortName.length() - "Mapping".length()).toUpperCase(Locale.ROOT));
            if (attrs.containsKey("method")) {
                safe = false;
                diagnostic("INVALID_COMPOSED_METHOD_ATTRIBUTE", "组合映射不支持 method 属性，不推测覆盖结果。", e);
            }
        } else if (attrs.containsKey("method")) {
            for (Expression expr : elements(attrs.get("method"))) {
                String verb = requestMethod(expr, names);
                if (verb == null) {
                    safe = false;
                    verbs.add("UNRESOLVED");
                    diagnostic("HTTP_METHOD_UNRESOLVED", "无法识别 HTTP method 表达式：" + raw(expr), evidence(file, expr));
                } else verbs.add(verb);
            }
        }
        if (verbs.isEmpty()) { verbs.add("ANY"); methodsSpecified = false; }
        return new Mapping(paths, new ArrayList<>(new TreeSet<>(verbs)), methodsSpecified, safe);
    }

    private static List<Expression> elements(Expression expr) {
        return expr instanceof ArrayInitializerExpr a ? new ArrayList<>(a.getValues()) : List.of(expr);
    }
    private static String requestMethod(Expression expr, Names names) {
        if (expr instanceof FieldAccessExpr f && VERBS.contains(f.getNameAsString())) {
            String scope = f.getScope().toString();
            if (scope.equals(WEB + "RequestMethod") || (scope.equals("RequestMethod") && names.importsType(WEB + "RequestMethod"))) return f.getNameAsString();
        }
        if (expr instanceof NameExpr n && VERBS.contains(n.getNameAsString()) && names.importsStatic(WEB + "RequestMethod", n.getNameAsString())) return n.getNameAsString();
        return null;
    }

    private void addEntry(String verb, PathPart base, PathPart local, String symbol, Map<String, Object> e, boolean safe,
                          String packageName, Set<String> annotations, List<Origin> origins, MethodDeclaration method, String file) {
        boolean declaredResolved = base.resolved && local.resolved;
        String declaredPath = declaredResolved ? normalize(base.value + "/" + local.value) : (!local.resolved ? local.raw : base.raw);
        FrameworkRules.Decision decision = rules.apply(packageName, annotations, declaredPath, declaredResolved);
        boolean resolved = decision.resolved();
        String path = decision.path();
        String id = "http:" + verb + " " + (resolved ? path : "?{" + path + "}");
        Entry entry = entries.computeIfAbsent(id, k -> new Entry(id, verb, path, resolved));
        String pathOrigin = decision.applicable() ? "framework_rule" : "declared";
        entry.candidates.put(declaredPath + "\u0000" + pathOrigin + "\u0000" + evidenceKey(e),
                object("declaredPath", declaredPath, "pathOrigin", pathOrigin, "evidence", e));
        entry.declarations.put(evidenceKey(e), e);
        if (!declaredResolved) {
            Map<String, Object> input = object("classExpression", base.raw, "methodExpression", local.raw, "evidence", e);
            entry.inputs.put(base.raw + "\u0000" + local.raw + "\u0000" + evidenceKey(e), input);
        }
        String key = id + "\u0000" + symbol + "\u0000handled_by";
        String certainty = safe && resolved && decision.valid() && !verb.equals("UNRESOLVED") ? "certain" : "unresolved";
        if (certainty.equals("unresolved")) entry.certainty = "unresolved";
        for (String ruleId : decision.ruleIds()) {
            String target = "rule:" + ruleId;
            String ruleKey = id + "\u0000" + target + "\u0000path_rule";
            edges.putIfAbsent(ruleKey, object("from", id, "to", target, "kind", "path_rule",
                    "origin", "declared_rule", "certainty", decision.valid() && resolved ? "certain" : "unresolved", "evidence", e));
        }
        Map<String, Object> previous = edges.get(key);
        if (!origins.isEmpty()) {
            var proof = new ArrayList<Map<String, Object>>();
            for (Origin origin : origins) {
                var ref = evidence(origin.owner.file, origin.annotation);
                entry.declarations.put(evidenceKey(ref), ref);
                proof.add(object("owner", origin.owner.id, "scope", origin.method == null ? "type" : origin.mapping == null ? "parameter" : "method", "evidence", ref));
                entry.contracts.add(SourceFingerprints.hash(origin.method == null ? origin.annotation : origin.method));
            }
            e = evidence(file, method);
            entry.declarations.put(evidenceKey(e), e);
            if (previous == null) edges.put(key, object("from", id, "to", symbol, "kind", "handled_by", "origin", "derived",
                    "certainty", certainty, "evidence", e, "interfaceMappings", proof));
            return;
        }
        if (previous == null) edges.put(key, object("from", id, "to", symbol, "kind", "handled_by", "origin", "derived", "certainty", certainty, "evidence", e));
        else {
            if (certainty.equals("unresolved")) previous.put("certainty", "unresolved");
            if (evidenceKey(e).compareTo(evidenceKey(evidenceOf(previous))) < 0) previous.put("evidence", e);
        }
    }

    static String normalize(String path) {
        String result = ("/" + path).replaceAll("/{2,}", "/");
        while (result.length() > 1 && result.endsWith("/")) result = result.substring(0, result.length() - 1);
        return result;
    }
    private record PathPart(String value, String raw, boolean resolved) {
        static PathPart empty() { return new PathPart("", "\"\"", true); }
    }
    private record Mapping(List<PathPart> paths, List<String> verbs, boolean methodsSpecified, boolean safe) {
        static Mapping empty() { return new Mapping(List.of(PathPart.empty()), List.of("ANY"), false, true); }
    }
    private static final class Entry {
        final String id, verb, path;
        String certainty = "certain";
        final boolean resolved;
        final SortedSet<String> contracts = new TreeSet<>();
        final SortedMap<String, Map<String, Object>> declarations = new TreeMap<>(), inputs = new TreeMap<>(), candidates = new TreeMap<>();
        Entry(String id, String verb, String path, boolean resolved) {
            this.id = id; this.verb = verb; this.path = path; this.resolved = resolved;
        }
        boolean hasPathConflict() {
            Map<String, Object> first = candidates.get(candidates.firstKey());
            return candidates.values().stream().anyMatch(candidate ->
                    !first.get("declaredPath").equals(candidate.get("declaredPath"))
                            || !first.get("pathOrigin").equals(candidate.get("pathOrigin")));
        }
        Map<String, Object> json() {
            Map<String, Object> representative = candidates.get(candidates.firstKey());
            Map<String, Object> result = object("id", id, "kind", "entrypoint", "protocol", "http", "httpMethod", verb, "path", path,
                    "pathResolved", resolved, "declaredPath", representative.get("declaredPath"), "pathOrigin", representative.get("pathOrigin"),
                    "certainty", certainty, "declaredIn", declarations.get(declarations.firstKey()), "declarations", new ArrayList<>(declarations.values()));
            if (!contracts.isEmpty()) result.put("interfaceHashes", new ArrayList<>(contracts));
            if (!inputs.isEmpty()) result.put("pathInputs", new ArrayList<>(inputs.values()));
            if (hasPathConflict()) result.put("pathCandidates", new ArrayList<>(candidates.values()));
            return result;
        }
    }

    /** Lexical import checks, not type resolution. Ambiguity must not become a certain edge. */
    private static final class Names {
        private final CompilationUnit unit;
        private final Set<String> declared = new HashSet<>();
        Names(CompilationUnit unit) { this.unit = unit; unit.findAll(TypeDeclaration.class).forEach(t -> declared.add(t.getNameAsString())); }
        boolean isController(AnnotationExpr a) { return matches(a, WEB + "RestController") || matches(a, CONTROLLER); }
        boolean exact(AnnotationExpr a, String qualified) {
            return a.getNameAsString().equals(qualified) || (matches(a, qualified) && unit.getImports().stream()
                    .anyMatch(i -> !i.isStatic() && !i.isAsterisk() && i.getNameAsString().equals(qualified)));
        }
        boolean matches(AnnotationExpr a, String qualified) {
            return a.getNameAsString().equals(qualified) || (a.getNameAsString().equals(qualified.substring(qualified.lastIndexOf('.') + 1)) && importsType(qualified));
        }
        boolean importsType(String qualified) {
            String shortName = qualified.substring(qualified.lastIndexOf('.') + 1);
            if (declared.contains(shortName)) return false;
            List<String> exact = unit.getImports().stream().filter(i -> !i.isStatic() && !i.isAsterisk() && i.getName().getIdentifier().equals(shortName)).map(ImportDeclaration::getNameAsString).toList();
            if (!exact.isEmpty()) return exact.size() == 1 && exact.get(0).equals(qualified);
            List<String> wildcards = unit.getImports().stream().filter(i -> !i.isStatic() && i.isAsterisk() && !i.getNameAsString().equals("java.lang")).map(ImportDeclaration::getNameAsString).toList();
            return wildcards.contains(qualified.substring(0, qualified.lastIndexOf('.')));
        }
        boolean importsStatic(String type, String name) {
            List<ImportDeclaration> imports = unit.getImports().stream().filter(ImportDeclaration::isStatic)
                    .filter(i -> i.isAsterisk() || i.getName().getIdentifier().equals(name)).toList();
            return imports.size() == 1 && imports.get(0).getNameAsString().equals(type + (imports.get(0).isAsterisk() ? "" : "." + name));
        }
        boolean ambiguous(AnnotationExpr a) {
            if (a.getNameAsString().contains(".")) return false;
            String shortName = a.getNameAsString();
            return unit.getImports().stream().noneMatch(i -> !i.isStatic() && !i.isAsterisk() && i.getName().getIdentifier().equals(shortName))
                    || declared.contains(shortName);
        }
        boolean customAnnotation(AnnotationExpr a) {
            String name = a.getNameAsString();
            if (name.contains(".")) return !(name.startsWith("java.") || name.startsWith("org.springframework.") || name.startsWith("io.swagger.") || name.startsWith("jakarta.") || name.startsWith("javax.") || name.startsWith("lombok."));
            // Known non-mapping annotations are out of scope, not skipped mappings.
            if (Set.of("Deprecated", "SuppressWarnings", "Override", "SafeVarargs", "FunctionalInterface").contains(name)) return false;
            List<ImportDeclaration> imports = unit.getImports().stream()
                    .filter(i -> !i.isStatic() && !i.isAsterisk() && i.getName().getIdentifier().equals(name)).toList();
            if (imports.isEmpty()) return true; // Same-file / same-package annotations may be composed mappings too.
            return imports.stream().anyMatch(i -> !i.getNameAsString().startsWith("java.") && !i.getNameAsString().startsWith("org.springframework.")
                    && !i.getNameAsString().startsWith("io.swagger.") && !i.getNameAsString().startsWith("jakarta.")
                    && !i.getNameAsString().startsWith("javax.") && !i.getNameAsString().startsWith("lombok."));
        }
    }
}
