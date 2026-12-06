package io.traqen.javaindex;

import com.github.javaparser.ast.AccessSpecifier;
import com.github.javaparser.ast.CompilationUnit;
import com.github.javaparser.ast.Node;
import com.github.javaparser.ast.body.*;
import com.github.javaparser.ast.expr.*;
import com.github.javaparser.ast.nodeTypes.NodeWithTypeArguments;
import com.github.javaparser.ast.type.Type;
import com.github.javaparser.resolution.MethodUsage;
import com.github.javaparser.resolution.declarations.ResolvedReferenceTypeDeclaration;
import com.github.javaparser.resolution.types.ResolvedReferenceType;
import java.nio.file.Path;
import java.util.*;
import static io.traqen.javaindex.IndexDocument.object;

/** Source-only discovery performed after attaching the symbol solver, before B-mode rekeying/BFS. */
public final class JobEntrypoints {
    public static final String SCHEDULE_EXPLANATION = "执行计划存放在数据库中，静态分析不可得";
    private final Map<String, TypeDeclaration<?>> sources;
    private final Set<String> duplicates;
    private final List<String> scanRoots;
    private final Map<String, Map<String, Object>> nodes = new TreeMap<>();
    private final Map<String, Map<String, Object>> edges = new TreeMap<>();
    private final List<Map<String, Object>> diagnostics = new ArrayList<>();
    private final Map<String, Entry> entries = new TreeMap<>();
    private final Path root;

    /**
     * Returns a deep copy of input, adding old-form source-erased symbols and job facts.
     * Compilation units must retain parser storage paths. Only entry classes inside scanRoots
     * qualify; inherited source methods and source meta-annotations may come from other roots.
     * No files are read here and no repository classes are loaded or executed.
     */
    public static Map<String, Object> discover(Map<String, Object> input, List<String> scanRoots,
                                               Map<String, TypeDeclaration<?>> sources,
                                               Set<String> duplicateSources, FrameworkRules rules) {
        Objects.requireNonNull(input); Objects.requireNonNull(scanRoots); Objects.requireNonNull(sources);
        Objects.requireNonNull(duplicateSources); Objects.requireNonNull(rules);
        Map<String, Object> output = copyMap(input);
        if (rules.jobRules().isEmpty()) return output;
        return new JobEntrypoints(scanRoots, sources, duplicateSources).run(output, rules);
    }

    private JobEntrypoints(List<String> scanRoots, Map<String, TypeDeclaration<?>> sources, Set<String> duplicates) {
        this.scanRoots = List.copyOf(scanRoots);
        this.sources = new TreeMap<>(sources);
        this.duplicates = Set.copyOf(duplicates);
        this.root = repositoryRoot(scanRoots, sources.values());
    }

    private Map<String, Object> run(Map<String, Object> output, FrameworkRules rules) {
        for (Map<String, Object> node : maps(output.get("nodes"))) nodes.put((String) node.get("id"), node);
        for (Map<String, Object> edge : maps(output.get("edges"))) edges.put(edgeKey(edge), edge);
        diagnostics.addAll(maps(output.get("diagnostics")));
        for (Map<String, Object> node : rules.nodes()) nodes.put((String) node.get("id"), copyMap(node));
        diagnostics.addAll(rules.diagnostics());
        if (root == null) {
            for (FrameworkRules.JobRule rule : rules.jobRules()) diagnostic("JOB_SOURCE_LOCATION_UNRESOLVED",
                    "Cannot derive a unique repository-relative location from source storage and scanRoots; no job entries inferred.",
                    map(nodes.get("rule:" + rule.id()).get("evidence")));
        } else for (FrameworkRules.JobRule rule : rules.jobRules()) discover(rule);
        for (Entry entry : entries.values()) {
            if (entry.beanOwners.size() > 1) {
                // Each rule may have only one owner; the union across rules can still collide.
                entry.certain = false;
                diagnostic("JOB_BEAN_NAME_COLLISION",
                        "Multiple source classes declare bean '" + entry.bean + "': " + String.join(", ", entry.beanOwners)
                                + "; className is only the lexically first eligible entry representative.", entry.declarations.firstEntry().getValue());
            }
            if (entry.methods.size() > 1 && entry.rules.size() > 1) {
                entry.certain = false;
                diagnostic("JOB_RULE_AMBIGUOUS", "Different job rules select different execution methods for bean '" + entry.bean + "'.",
                        entry.declarations.firstEntry().getValue());
            }
            nodes.put(entry.id(), entry.json());
            if (!entry.certain) for (Map<String, Object> edge : edges.values())
                if (entry.id().equals(edge.get("from"))) edge.put("certainty", "unresolved");
        }
        output.put("nodes", new ArrayList<>(nodes.values()));
        output.put("edges", new ArrayList<>(edges.values()));
        diagnostics.sort(Comparator.comparing((Map<String, Object> d) -> evidenceKey(map(d.get("evidence"))))
                .thenComparing(d -> d.get("code").toString()).thenComparing(d -> d.get("message").toString()));
        output.put("diagnostics", new ArrayList<>(new LinkedHashSet<>(diagnostics)));
        return output;
    }

    private void discover(FrameworkRules.JobRule rule) {
        // Bean collisions include concrete components outside scanRoots and non-handler components.
        Map<String, SortedSet<String>> beanOwners = new TreeMap<>();
        Map<String, Component> components = new TreeMap<>();
        for (var source : sources.entrySet()) {
            TypeDeclaration<?> type = source.getValue();
            if (!(type instanceof ClassOrInterfaceDeclaration c) || c.isInterface()) continue;
            Component component = component(type, rule, new HashSet<>());
            components.put(source.getKey(), component);
            if (!c.isAbstract() && component.bean != null)
                beanOwners.computeIfAbsent(component.bean, ignored -> new TreeSet<>()).add(source.getKey());
        }
        for (var source : sources.entrySet()) {
            String className = source.getKey();
            TypeDeclaration<?> type = source.getValue();
            String file = file(type);
            if (file == null || !inScan(file) || !(type instanceof ClassOrInterfaceDeclaration clazz) || clazz.isInterface()) continue;
            Component component = components.get(className);
            ResolvedReferenceTypeDeclaration resolved;
            List<ResolvedReferenceType> ancestors;
            try {
                resolved = clazz.resolve();
                ancestors = resolved.getAllAncestors(); // strict: unresolved ancestors must not be silently discarded
            } catch (RuntimeException | StackOverflowError failure) {
                if (component.present || mentionsHandler(clazz, rule)) diagnostic("JOB_HANDLER_INTERFACE_UNRESOLVED",
                        "Cannot prove the complete ancestor chain for possible job class " + className + ".", evidence(file, clazz));
                continue;
            }
            Optional<ResolvedReferenceType> handler = ancestors.stream().filter(a -> a.getQualifiedName().equals(rule.handlerInterface())).findFirst();
            if (handler.isEmpty()) continue;
            if (clazz.isAbstract()) {
                diagnostic("JOB_CLASS_ABSTRACT", "Job handler class is abstract; no entry created: " + className, evidence(file, clazz)); continue;
            }
            if (duplicates.contains(className) || ancestors.stream().anyMatch(a -> duplicates.contains(a.getQualifiedName()))) {
                diagnostic("JOB_SOURCE_TYPE_COLLISION", "Job class or ancestor has duplicate source declarations; no unique entry inferred: " + className,
                        evidence(file, clazz)); continue;
            }
            if (!component.present) {
                diagnostic("JOB_COMPONENT_MISSING", "Job handler lacks the configured component annotation or a provable source meta-annotation: " + className,
                        evidence(file, clazz)); continue;
            }
            if (component.bean == null) {
                diagnostic("JOB_BEAN_NAME_UNRESOLVED", "Cannot determine the component bean name for " + className + ": " + component.reason,
                        evidence(file, component.annotation == null ? clazz : component.annotation)); continue;
            }
            try {
                if (handler.get().getTypeDeclaration().isEmpty() || !handler.get().getTypeDeclaration().orElseThrow().isInterface())
                    throw new IllegalStateException("Configured handler is not an interface");
                List<MethodUsage> contract = handler.get().getTypeDeclaration().orElseThrow().getAllMethods().stream()
                        .filter(m -> signature(m, rule)).filter(m -> !m.getDeclaration().isStatic()).toList();
                if (contract.size() != 1) throw new IllegalStateException("Handler contract is not unique");
                List<MethodUsage> candidates = resolved.getAllMethods().stream().filter(m -> signature(m, rule))
                        .filter(m -> !m.getDeclaration().isAbstract() && !m.getDeclaration().isStatic())
                        .filter(m -> m.getDeclaration().accessSpecifier() == AccessSpecifier.PUBLIC
                                || m.declaringType().isInterface() && m.getDeclaration().accessSpecifier() == AccessSpecifier.NONE).toList();
                MethodUsage chosen = mostSpecific(candidates);
                if (chosen == null) throw new IllegalStateException("Execution method is missing or ambiguous");
                String declaringClass = chosen.declaringType().getQualifiedName();
                TypeDeclaration<?> owner = sources.get(declaringClass);
                Optional<Node> ast = chosen.getDeclaration().toAst();
                if (owner == null || duplicates.contains(declaringClass) || ast.isEmpty() || !(ast.get() instanceof MethodDeclaration method))
                    throw new IllegalStateException("Execution method is not a unique source declaration");
                List<MethodDeclaration> exact = owner.getMethodsByName(rule.entryMethod()).stream()
                        .filter(m -> m.getRange().equals(method.getRange())).toList();
                String methodFile = file(owner);
                if (exact.size() != 1 || methodFile == null || exact.get(0).getBody().isEmpty())
                    throw new IllegalStateException("Execution method source location is not unique");
                add(rule, className, component, beanOwners.get(component.bean), declaringClass, exact.get(0), methodFile);
            } catch (RuntimeException | StackOverflowError failure) {
                diagnostic("JOB_ENTRY_METHOD_UNRESOLVED", "Cannot prove a unique public source execution method with the configured signature for " + className + ".",
                        evidence(file, clazz));
            }
        }
    }

    private void add(FrameworkRules.JobRule rule, String className, Component component, SortedSet<String> beanOwners,
                     String declaringClass, MethodDeclaration method, String methodFile) {
        List<String> params = method.getParameters().stream().map(p -> erased(p.getType()) + (p.isVarArgs() ? "..." : "")).toList();
        String methodId = "java:" + declaringClass + "#" + method.getNameAsString() + "(" + String.join(",", params) + ")";
        Map<String, Object> methodEvidence = evidence(methodFile, method);
        Map<String, Object> symbol = object("id", methodId, "kind", "symbol", "symbolKind", "method", "className", declaringClass,
                "methodName", method.getNameAsString(), "paramTypes", params, "evidence", methodEvidence);
        Map<String, Object> previous = nodes.putIfAbsent(methodId, symbol);
        boolean collision = previous != null && !previous.equals(symbol);
        if (collision) diagnostic("SYMBOL_ID_COLLISION", "Source-erased job method identity is not unique; related facts are unresolved.", methodEvidence);
        Map<String, Object> declaration = evidence(file(sources.get(className)), component.annotation);
        Entry entry = entries.computeIfAbsent(component.bean, Entry::new);
        entry.classes.add(className);
        entry.beanOwners.addAll(beanOwners);
        entry.methods.add(methodId);
        entry.rules.add(rule.id());
        entry.declarations.put(evidenceKey(declaration), declaration);
        entry.certain &= rule.valid() && beanOwners.size() == 1 && !collision;
        edge(entry.id(), methodId, "handled_by", "derived", entry.certain, methodEvidence);
        edge(entry.id(), "rule:" + rule.id(), "job_rule", "declared_rule", entry.certain, declaration);
        if (collision) for (Map<String, Object> edge : edges.values()) if (methodId.equals(edge.get("to"))) {
            edge.put("certainty", "unresolved");
            Map<String, Object> existingEntry = nodes.get(edge.get("from"));
            if (existingEntry != null && "entrypoint".equals(existingEntry.get("kind"))) existingEntry.put("certainty", "unresolved");
            for (Entry affected : entries.values()) if (affected.id().equals(edge.get("from"))) affected.certain = false;
        }
    }

    private static boolean signature(MethodUsage method, FrameworkRules.JobRule rule) {
        if (!method.getName().equals(rule.entryMethod()) || method.getNoParams() != rule.paramTypes().size()) return false;
        for (int i = 0; i < method.getNoParams(); i++) if (!method.getParamType(i).erasure().describe().equals(rule.paramTypes().get(i))) return false;
        return true;
    }

    private static MethodUsage mostSpecific(List<MethodUsage> methods) {
        // A class declaration wins over interface defaults, including inherited class methods.
        List<MethodUsage> classes = methods.stream().filter(m -> !m.declaringType().isInterface()).toList();
        List<MethodUsage> pool = classes.isEmpty() ? methods : classes;
        Map<String, MethodUsage> unique = new TreeMap<>();
        for (MethodUsage method : pool) unique.putIfAbsent(method.getDeclaration().getQualifiedSignature(), method);
        List<MethodUsage> best = unique.values().stream().filter(candidate -> unique.values().stream().allMatch(other ->
                candidate.declaringType().getQualifiedName().equals(other.declaringType().getQualifiedName())
                        || candidate.declaringType().getAllAncestors().stream().anyMatch(a -> a.getQualifiedName().equals(other.declaringType().getQualifiedName())))).toList();
        return best.size() == 1 ? best.get(0) : null;
    }

    private record Component(boolean present, String bean, AnnotationExpr annotation, String reason) { }

    private Component component(TypeDeclaration<?> type, FrameworkRules.JobRule rule, Set<String> visiting) {
        List<Component> found = new ArrayList<>();
        for (AnnotationExpr annotation : type.getAnnotations()) {
            String name = annotationName(annotation);
            if (name == null) continue;
            if (name.equals(rule.componentAnnotation())) {
                if (duplicates.contains(name)) found.add(new Component(true, null, annotation, "configured component annotation has duplicate source declarations"));
                else found.add(bean(type, annotation, null));
            } else {
                TypeDeclaration<?> definition = sources.get(name);
                if (!(definition instanceof AnnotationDeclaration) || !visiting.add(name)) continue;
                Component meta = component(definition, rule, visiting);
                visiting.remove(name);
                if (!meta.present) continue;
                if (duplicates.contains(name) || meta.bean == null || hasMetaName(definition, rule, new HashSet<>()))
                    found.add(new Component(true, null, annotation, "duplicate/unsupported named source meta-annotation"));
                else found.add(bean(type, annotation, (AnnotationDeclaration) definition));
            }
        }
        if (found.isEmpty()) return new Component(false, null, null, "component identity not proved");
        if (found.size() != 1) return new Component(true, null, found.get(0).annotation, "multiple component annotations");
        return found.get(0);
    }

    private boolean hasMetaName(TypeDeclaration<?> definition, FrameworkRules.JobRule rule, Set<String> seen) {
        for (AnnotationExpr annotation : definition.getAnnotations()) {
            String name = annotationName(annotation);
            if (name == null || !seen.add(name)) continue;
            if (name.equals(rule.componentAnnotation()) && !annotation.isMarkerAnnotationExpr()) return true;
            TypeDeclaration<?> next = sources.get(name);
            if (next instanceof AnnotationDeclaration && hasMetaName(next, rule, seen)) return true;
        }
        return false;
    }

    private Component bean(TypeDeclaration<?> type, AnnotationExpr annotation, AnnotationDeclaration definition) {
        Expression value = null;
        if (annotation instanceof SingleMemberAnnotationExpr single) value = single.getMemberValue();
        else if (annotation instanceof NormalAnnotationExpr normal) {
            if (normal.getPairs().size() > 1 || normal.getPairs().stream().anyMatch(p -> !p.getNameAsString().equals("value")))
                return new Component(true, null, annotation, "unsupported component attributes");
            if (!normal.getPairs().isEmpty()) value = normal.getPairs().get(0).getValue();
        }
        if (definition != null) {
            if (value != null && definition.getMembers().stream().noneMatch(m -> m instanceof AnnotationMemberDeclaration a && a.getNameAsString().equals("value")))
                return new Component(true, null, annotation, "source meta-annotation has no value member");
            for (AnnotationMemberDeclaration member : definition.findAll(AnnotationMemberDeclaration.class)) {
                if (!member.getAnnotations().isEmpty()) return new Component(true, null, annotation, "annotation aliases are not modeled");
                if (member.getNameAsString().equals("value")) {
                    try {
                        if (!member.getType().resolve().describe().equals("java.lang.String"))
                            return new Component(true, null, annotation, "meta-annotation value is not String");
                    } catch (RuntimeException | StackOverflowError failure) {
                        return new Component(true, null, annotation, "meta-annotation value type is unresolved");
                    }
                    if (value == null) value = member.getDefaultValue().orElse(null);
                }
            }
        }
        if (value != null && !(value instanceof StringLiteralExpr)) return new Component(true, null, annotation, "bean value is not a string literal");
        String bean = value == null ? "" : ((StringLiteralExpr) value).asString();
        if (bean.contains("${") || bean.contains("#{") || bean.chars().anyMatch(Character::isISOControl) || !bean.isEmpty() && bean.isBlank())
            return new Component(true, null, annotation, "bean value contains placeholders, controls or only whitespace");
        if (bean.isEmpty()) {
            String simple = type.getNameAsString();
            int first = simple.codePointAt(0);
            bean = new String(Character.toChars(Character.toLowerCase(first))) + simple.substring(Character.charCount(first));
        }
        return new Component(true, bean, annotation, "");
    }

    private String annotationName(AnnotationExpr annotation) {
        try { return annotation.resolve().getQualifiedName(); }
        catch (RuntimeException | StackOverflowError failure) {
            // Explicit import / source identity is still provable without a Spring jar.
            // Do not guess a wildcard library annotation from its simple name.
            return StaticSourceFacts.qualify(annotation, annotation.getNameAsString(), sources.keySet());
        }
    }

    private static boolean mentionsHandler(ClassOrInterfaceDeclaration type, FrameworkRules.JobRule rule) {
        String simple = rule.handlerInterface().substring(rule.handlerInterface().lastIndexOf('.') + 1);
        return type.getImplementedTypes().stream().anyMatch(t -> t.getNameAsString().equals(simple))
                || type.getExtendedTypes().stream().anyMatch(t -> t.getNameAsString().equals(simple));
    }

    private static final class Entry {
        final String bean;
        final SortedSet<String> classes = new TreeSet<>();
        final SortedSet<String> beanOwners = new TreeSet<>();
        final Set<String> methods = new TreeSet<>();
        final Set<String> rules = new TreeSet<>();
        final TreeMap<String, Map<String, Object>> declarations = new TreeMap<>();
        boolean certain = true;
        Entry(String bean) { this.bean = bean; }
        String id() { return "job:" + bean; }
        Map<String, Object> json() {
            return object("id", id(), "kind", "entrypoint", "protocol", "job", "className", classes.first(), "beanName", bean,
                    "schedule", null, "scheduleExplanation", SCHEDULE_EXPLANATION, "certainty", certain ? "certain" : "unresolved",
                    "declaredIn", declarations.firstEntry().getValue(), "declarations", new ArrayList<>(declarations.values()));
        }
    }

    private boolean inScan(String file) { return scanRoots.stream().anyMatch(scan -> file.startsWith(scan + "/")); }
    private String file(TypeDeclaration<?> type) {
        Path path = storage(type);
        return path == null || root == null || !path.startsWith(root) ? null : root.relativize(path).toString().replace('\\', '/');
    }
    private static Path storage(TypeDeclaration<?> type) {
        return type.findCompilationUnit().flatMap(CompilationUnit::getStorage).map(s -> s.getPath().toAbsolutePath().normalize()).orElse(null);
    }
    private static Path repositoryRoot(List<String> scanRoots, Collection<TypeDeclaration<?>> sources) {
        Set<Path> candidates = new HashSet<>();
        List<Path> paths = sources.stream().map(JobEntrypoints::storage).filter(Objects::nonNull).distinct().toList();
        for (Path path : paths) for (String scan : scanRoots) {
            Path suffix = Path.of(scan).normalize();
            if (suffix.isAbsolute() || suffix.getNameCount() == 0 || scan.contains("..")) continue;
            for (Path at = path.getParent(); at != null; at = at.getParent()) if (at.endsWith(suffix)) {
                Path parent = at;
                for (int i = 0; i < suffix.getNameCount(); i++) parent = parent.getParent();
                if (parent != null) candidates.add(parent);
            }
        }
        candidates.removeIf(candidate -> paths.stream().anyMatch(path -> !path.startsWith(candidate)));
        return candidates.size() == 1 ? candidates.iterator().next() : null;
    }
    private void edge(String from, String to, String kind, String origin, boolean certain, Map<String, Object> evidence) {
        Map<String, Object> edge = object("from", from, "to", to, "kind", kind, "origin", origin,
                "certainty", certain ? "certain" : "unresolved", "evidence", evidence);
        Map<String, Object> prior = edges.putIfAbsent(edgeKey(edge), edge);
        if (prior != null) {
            if (!certain) prior.put("certainty", "unresolved");
            TreeMap<String, Map<String, Object>> all = new TreeMap<>();
            Map<String, Object> original = map(prior.get("evidence"));
            all.put(evidenceKey(original), original);
            if (prior.containsKey("evidences")) for (Map<String, Object> item : maps(prior.get("evidences"))) all.put(evidenceKey(item), item);
            all.put(evidenceKey(evidence), evidence);
            prior.put("evidence", all.firstEntry().getValue());
            if (all.size() > 1) prior.put("evidences", new ArrayList<>(all.values()));
        }
    }
    private void diagnostic(String code, String message, Map<String, Object> evidence) {
        diagnostics.add(object("code", code, "message", message, "evidence", evidence));
    }
    private static String erased(Type type) {
        Type copy = type.clone();
        copy.walk(node -> {
            if (node instanceof NodeWithTypeArguments<?> arguments) arguments.removeTypeArguments();
            if (node instanceof Type t) t.getAnnotations().clear();
        });
        return copy.toString();
    }
    private static Map<String, Object> evidence(String file, Node node) {
        return object("file", file, "startLine", node.getBegin().orElseThrow().line, "endLine", node.getEnd().orElseThrow().line);
    }
    private static String evidenceKey(Map<String, Object> evidence) { return IndexDocument.evidenceKey(evidence); }
    private static String edgeKey(Map<String, Object> edge) { return edge.get("from") + "\u0000" + edge.get("to") + "\u0000" + edge.get("kind"); }
    @SuppressWarnings("unchecked")
    private static Map<String, Object> map(Object value) { return (Map<String, Object>) value; }
    @SuppressWarnings("unchecked")
    private static List<Map<String, Object>> maps(Object value) { return (List<Map<String, Object>>) value; }
    private static Object copy(Object value) {
        if (value instanceof Map<?, ?> map) return copyMap(map);
        if (value instanceof List<?> list) return new ArrayList<>(list.stream().map(JobEntrypoints::copy).toList());
        return value;
    }
    private static Map<String, Object> copyMap(Map<?, ?> input) {
        Map<String, Object> result = new LinkedHashMap<>();
        input.forEach((key, value) -> result.put((String) key, copy(value)));
        return result;
    }
}
