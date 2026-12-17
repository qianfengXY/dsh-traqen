package io.traqen.javaindex;

import com.github.javaparser.*;
import com.github.javaparser.ast.*;
import com.github.javaparser.ast.body.*;
import com.github.javaparser.ast.expr.*;
import com.github.javaparser.ast.nodeTypes.NodeWithTypeArguments;
import com.github.javaparser.ast.type.Type;
import com.github.javaparser.resolution.MethodUsage;
import com.github.javaparser.resolution.declarations.*;
import com.github.javaparser.resolution.types.*;
import com.github.javaparser.symbolsolver.JavaSymbolSolver;
import com.github.javaparser.symbolsolver.resolution.typesolvers.*;
import java.io.IOException;
import java.nio.charset.StandardCharsets;
import java.nio.file.*;
import java.nio.file.attribute.BasicFileAttributes;
import java.util.*;
import static io.traqen.javaindex.IndexDocument.object;

/** Source-only, statically resolved reachability. An invocation owns all mutable state. */
public final class CallChainAnalyzer {
    public record Metrics(long totalCalls, long resolvedCalls, long lombokAccessorCalls, long unresolvedCalls) { }
    public record AnalysisResult(Map<String, Object> document, Metrics metrics, List<Map<String, Object>> classificationProofs) {
        public AnalysisResult(Map<String, Object> document, Metrics metrics) { this(document, metrics, List.of()); }
    }

    public static Map<String, Object> enrich(Path repoRoot, List<String> sourceRoots, List<Path> jars,
                                              Map<String, Object> httpIndex) throws IOException {
        return analyze(repoRoot, sourceRoots, jars, httpIndex).document();
    }
    public static AnalysisResult analyze(Path repoRoot, List<String> sourceRoots, List<Path> jars,
                                          Map<String, Object> httpIndex) throws IOException {
        return analyze(repoRoot, sourceRoots, jars, httpIndex, FrameworkRules.none());
    }
    public static AnalysisResult analyze(Path repoRoot, List<String> sourceRoots, List<Path> jars,
                                          Map<String, Object> httpIndex, FrameworkRules rules) throws IOException {
        return analyze(repoRoot, sourceRoots, jars, httpIndex, rules, List.of(), List.of());
    }

    /** Test loading happens only after the unchanged production pass has completed. */
    public static AnalysisResult analyze(Path repoRoot, List<String> sourceRoots, List<Path> jars,
                                          Map<String, Object> httpIndex, FrameworkRules rules,
                                          List<String> testRoots) throws IOException {
        return analyze(repoRoot, sourceRoots, jars, httpIndex, rules, testRoots, List.of());
    }

    public static AnalysisResult analyze(Path repoRoot, List<String> sourceRoots, List<Path> jars,
                                          Map<String, Object> httpIndex, FrameworkRules rules,
                                          List<String> testRoots, List<String> configFiles) throws IOException {
        return analyze(repoRoot, sourceRoots, jars, httpIndex, rules, testRoots, configFiles, false, false);
    }

    /** Opt-in project inventory; historical overloads retain their reachable-entrypoint contract. */
    public static AnalysisResult analyze(Path repoRoot, List<String> sourceRoots, List<Path> jars,
                                          Map<String, Object> httpIndex, FrameworkRules rules,
                                          List<String> testRoots, List<String> configFiles,
                                          boolean allMethods, boolean noConfigValues) throws IOException {
        return analyze(repoRoot, sourceRoots, jars, httpIndex, rules, testRoots, configFiles, allMethods, noConfigValues, false);
    }

    public static AnalysisResult analyze(Path repoRoot, List<String> sourceRoots, List<Path> jars,
                                          Map<String, Object> httpIndex, FrameworkRules rules,
                                          List<String> testRoots, List<String> configFiles,
                                          boolean allMethods, boolean noConfigValues, boolean frameworkInference) throws IOException {
        if (noConfigValues && !configFiles.isEmpty()) throw new IOException("no-config-values forbids config-file");
        if (!testRoots.isEmpty() && sourceRoots.isEmpty()) throw new IOException("test-root requires source-root");
        ConfigFiles configs = ConfigFiles.read(repoRoot, configFiles);
        CallChainAnalyzer analyzer = new CallChainAnalyzer();
        analyzer.allMethods = allMethods;
        analyzer.noConfigValues = noConfigValues;
        analyzer.frameworkInference = frameworkInference;
        TestSources.Inputs tests = TestSources.read(repoRoot.toRealPath(), testRoots);
        long productionStart = PhaseTimings.now();
        AnalysisResult production = analyzer.run(repoRoot, sourceRoots, jars, httpIndex, rules);
        PhaseTimings.add("production_total_ms", productionStart);
        AnalysisReuse.capture("production", production.document());
        long testsStart = PhaseTimings.now();
        AnalysisResult complete = tests.roots().isEmpty() ? production : analyzer.withTests(tests, production);
        PhaseTimings.add("test_links_total_ms", testsStart);
        AnalysisReuse.capture("tests", complete.document());
        long enrichmentStart = PhaseTimings.now();
        // Run last: configuration proof must not perturb the historical call resolver/cache order.
        List<ConfigLinkage.Source> sources = analyzer.types.values().stream()
                .filter(t -> !t.testSource && !t.duplicate && t.anonymous == null)
                .map(t -> {
                    Map<String, MethodDeclaration> emitted = new TreeMap<>();
                    for (MethodInfo method : t.methods) if (method.id != null && analyzer.nodes.containsKey(method.id))
                        emitted.put(method.id, method.ast);
                    return new ConfigLinkage.Source(t.name, t.file, t.ast, emitted);
                }).toList();
        ProgressEvents.stage("config-linking", "running");
        Map<String, Object> linked = ConfigLinkage.enrich(complete.document(), sources, configs,
                (owner, field, getter) -> {
                    TypeInfo info = analyzer.types.get(owner);
                    return info != null && generatedAccessor(info.ast, field, getter)
                            && analyzer.accessorOptions(info, field).isPresent();
                });
        ProgressEvents.stage("config-linking", "done");
        // Documentation is syntax-only and runs after all production/test/config analysis.
        ApiDocExtractor.enrich(linked, analyzer.types.values().stream()
                .filter(t -> !t.testSource && !t.duplicate && t.anonymous == null)
                .map(t -> new ApiDocExtractor.Source(t.name, t.file, t.ast)).toList());
        analyzer.dataOperations(linked, sourceRoots);
        if (frameworkInference) analyzer.serviceOperations(linked, sourceRoots);
        // Defaults are an additive syntax-only pass after every historical resolver/cache user.
        if (!noConfigValues) ConfigDefaults.enrich(linked, sources);
        // T47 is deliberately last: proof/classification must not perturb historical inference.
        ProgressEvents.stage("unresolved-classification", "running");
        analyzer.unresolvedCalls(linked);
        ProgressEvents.stage("unresolved-classification", "done");
        ProgressEvents.stage("noise-classification", "running");
        analyzer.classifyNoise(linked);
        ProgressEvents.stage("noise-classification", "done");
        analyzer.releaseResolutionScratch();
        ProgressEvents.stage("syntax-postpasses", "running");
        // T60 is a syntax-only post-pass: never perturb historical solver/cache traversal.
        Map<String, DataOperationAdapter.Source> persistenceSources = new TreeMap<>();
        for (TypeInfo type : analyzer.types.values()) if (!type.testSource && !type.duplicate && type.anonymous == null)
            persistenceSources.put(type.name, new DataOperationAdapter.Source(type.name, type.file, type.ast));
        JpaDataOperationAdapter.enrich(linked, new DataOperationAdapter.Context(analyzer.root, sourceRoots, persistenceSources));
        Map<String, DataOperationAdapter.Source> httpTestSources = new TreeMap<>();
        for (TypeInfo type : analyzer.types.values()) if (!type.duplicate && type.anonymous == null)
            httpTestSources.put(type.name, new DataOperationAdapter.Source(type.name, type.file, type.ast));
        HttpTestLinkage.enrich(linked, httpTestSources);
        // T87 is another post-pass: no symbol-solver calls, no route/call/table synthesis.
        Set<String> uncertainTypes = new HashSet<>();
        for (TypeInfo type : analyzer.types.values()) if (type.duplicate) uncertainTypes.add(type.name);
        ProjectBoundaryDiagnostics.controllers(linked, persistenceSources, uncertainTypes);
        ProgressEvents.stage("syntax-postpasses", "done");
        PhaseTimings.add("global_enrichment_ms", enrichmentStart);
        return new AnalysisResult(linked, complete.metrics(), List.copyOf(analyzer.classificationProofs));
    }

    private static final String BASE_MAPPER = "com.baomidou.mybatisplus.core.mapper.BaseMapper";
    private static final String TABLE_NAME = "com.baomidou.mybatisplus.annotation.TableName";
    private static final int MAX_MODELED_EXPRESSION_DEPTH = 128;
    private static final int MAX_ANCESTOR_NAME_CACHE_TYPES = 8192;
    private static final int MAX_ANCESTOR_NAMES_PER_TYPE = 64;
    private static final int MAX_ANCESTOR_NAME_CACHE_CHARACTERS = 4 * 1024 * 1024;
    private static final int MAX_MAPPER_ENTITY_CACHE_ENTRIES = 8192;
    private static final int MAX_MAPPER_ENTITY_CACHE_CHARACTERS = 4 * 1024 * 1024;
    private static final int MAX_SOURCE_SUBTYPE_MEMO_ENTRIES = 8192;
    private static final int MAX_SOURCE_PARENT_NAME_CACHE_ENTRIES = 32_768;
    private static final int MAX_SOURCE_PARENT_NAME_CACHE_CHARACTERS = 4 * 1024 * 1024;
    private static final Set<String> SQL_ANNOTATIONS = Set.of("Select", "Insert", "Update", "Delete",
            "SelectProvider", "InsertProvider", "UpdateProvider", "DeleteProvider");
    private Path root;
    private CombinedTypeSolver solver;
    private LombokConfiguration lombokConfiguration;
    private LombokLogModel lombokLogModel;
    private LombokBuilderModel lombokBuilderModel;
    private OverloadIndependentMapperAccess overloadIndependentMapperAccess;
    private MockOrigins mockOrigins;
    private FrameworkRules frameworkRules;
    private boolean allMethods, noConfigValues, frameworkInference;
    private List<String> frameworkModels = List.of();
    private final Map<ObjectCreationExpr, TypeInfo> anonymousTypes = new IdentityHashMap<>();
    private final Map<String, ObjectCreationExpr> anonymousNames = new HashMap<>();
    private final Map<String, MethodInfo> anonymousLocations = new HashMap<>();
    private final Map<TypeDeclaration<?>, String> sourceFiles = new IdentityHashMap<>();
    private final Set<MethodCallExpr> modeledLogCalls = Collections.newSetFromMap(new IdentityHashMap<>());
    private final Map<String, LombokConfiguration.Settings> lombokSettings = new HashMap<>();
    private final Map<FieldDeclaration, Optional<AccessorOptions>> accessorOptionsCache = new IdentityHashMap<>();
    private final Set<TypeDeclaration<?>> unsupportedAccessors = Collections.newSetFromMap(new IdentityHashMap<>());
    private final SortedMap<String, TypeInfo> types = new TreeMap<>();
    private final Map<String, List<MethodInfo>> locations = new HashMap<>();
    private final Map<String, List<MethodInfo>> oldIds = new HashMap<>();
    private final SortedMap<String, Map<String, Object>> nodes = new TreeMap<>();
    private final SortedMap<String, Edge> edges = new TreeMap<>();
    private final List<Map<String, Object>> diagnostics = new ArrayList<>();
    private final ArrayDeque<MethodInfo> queue = new ArrayDeque<>();
    private final ArrayDeque<MethodInfo> anonymousPending = new ArrayDeque<>();
    private final Set<String> visited = new HashSet<>();
    private final Set<String> checkedSignatures = new HashSet<>();
    private final Set<String> invalidSymbolIds = new HashSet<>();
    private final Map<String, Optional<MapperInfo>> mapperCache = new HashMap<>();
    private final Set<String> mapperDiagnosed = new HashSet<>();
    // Complete successful ancestry names only; never retain resolver objects or failed lookups.
    private final Map<TypeInfo, Set<String>> implementationAncestorNames = new IdentityHashMap<>();
    private int implementationAncestorNameCharacters;
    private final Map<com.github.javaparser.ast.type.ClassOrInterfaceType, String> sourceParentNames = new IdentityHashMap<>();
    private int sourceParentNameCharacters;
    private final Map<TypeInfo, Boolean> sourceSubtypeMemo = new IdentityHashMap<>();
    private String sourceSubtypeMemoTarget;
    private long implementationCandidateVisits, implementationAncestorAttempts, implementationAncestorFailures;
    private long implementationAncestorNegativeHits, sourceSubtypeMemoHits;
    private final Map<TypeInfo, String> mapperEntityNames = new IdentityHashMap<>();
    private int mapperEntityNameCharacters;
    private long mapperEntityAttempts, mapperEntityCacheHits, mapperEntityFailures;
    private final Map<Expression, Optional<ResolvedType>> expressionTypes = new IdentityHashMap<>();
    private final Set<Expression> expressionsInProgress = Collections.newSetFromMap(new IdentityHashMap<>());
    private long totalCalls, resolvedCalls, lombokAccessorCalls, unresolvedCalls;

    /** After classification, only types/root and the serialized document/proofs feed later passes. */
    private void releaseResolutionScratch() {
        expressionTypes.clear(); expressionsInProgress.clear();
        noiseTypes.clear(); noisePending.clear();
        anonymousTypes.clear(); anonymousNames.clear(); anonymousLocations.clear();
        locations.clear(); oldIds.clear(); sourceFiles.clear();
        modeledLogCalls.clear(); lombokSettings.clear(); accessorOptionsCache.clear(); unsupportedAccessors.clear();
        queue.clear(); anonymousPending.clear(); visited.clear(); checkedSignatures.clear(); invalidSymbolIds.clear();
        mapperCache.clear(); mapperDiagnosed.clear();
        implementationAncestorNames.clear(); implementationAncestorNameCharacters = 0;
        sourceParentNames.clear(); sourceParentNameCharacters = 0;
        clearSourceSubtypeMemo(); clearMapperEntityNames();
        // run/withTests serialize into separate lists/maps. Clear only these owned outer
        // containers, never shared node/diagnostic/evidence payload maps or Edge contents.
        nodes.clear(); edges.clear(); diagnostics.clear();
        noiseBuilderModel = null; lombokBuilderModel = null; lombokLogModel = null;
        overloadIndependentMapperAccess = null; mockOrigins = null;
        // Keep types (including their ASTs), root, classificationProofs and solver/configuration.
        // This is not a global JavaParser cache reset or a claim that all ASTs become collectible.
    }

    private AnalysisResult run(Path repoRoot, List<String> suppliedRoots, List<Path> jars,
                               Map<String, Object> input, FrameworkRules rules) throws IOException {
        root = repoRoot.toRealPath();
        frameworkRules = rules;
        SortedSet<String> sourceRoots = new TreeSet<>();
        SortedSet<Path> files = new TreeSet<>(Comparator.comparing(this::relative));
        if (suppliedRoots.isEmpty()) throw new IOException("At least one source-root is required");
        for (String supplied : suppliedRoots) {
            Path rel = Path.of(supplied);
            if (rel.isAbsolute() || rel.toString().isEmpty() || segment(rel, "..") || forbidden(rel)
                    || !supplied.replace('\\', '/').matches("(?:.*/)?src/main/java(?:/.*)?"))
                throw new IOException("source-root must be within repository src/main/java");
            rel = rel.normalize();
            Path dir = root.resolve(rel);
            rejectLinks(dir);
            if (!Files.isDirectory(dir, LinkOption.NOFOLLOW_LINKS)) throw new IOException("source-root is not a directory: " + supplied);
            sourceRoots.add(relative(dir));
            Files.walkFileTree(dir, new SimpleFileVisitor<>() {
                @Override public FileVisitResult preVisitDirectory(Path path, BasicFileAttributes attrs) throws IOException {
                    if (forbidden(root.relativize(path))) throw new IOException("Forbidden source directory");
                    return FileVisitResult.CONTINUE;
                }
                @Override public FileVisitResult visitFile(Path path, BasicFileAttributes attrs) throws IOException {
                    if (attrs.isSymbolicLink()) throw new IOException("Symbolic links in source roots are not supported");
                    if (attrs.isRegularFile() && path.getFileName().toString().endsWith(".java")) files.add(path);
                    return FileVisitResult.CONTINUE;
                }
            });
        }
        solver = new CombinedTypeSolver();
        solver.add(new ReflectionTypeSolver(true)); // JDK only; never the analyzer's own application classpath.
        ParserConfiguration config = new ParserConfiguration().setLanguageLevel(ParserConfiguration.LanguageLevel.JAVA_21)
                .setCharacterEncoding(StandardCharsets.UTF_8).setSymbolResolver(new JavaSymbolSolver(solver));
        SourceAstCache sourceAsts = new SourceAstCache();
        for (String dir : sourceRoots) solver.add(sourceAsts.solver(root.resolve(dir), config));
        for (Path jar : new TreeSet<>(jars)) solver.add(new JarTypeSolver(jar.toString()));
        if (frameworkInference) frameworkModels = FrameworkInference.install(solver);
        JavaParser parser = new JavaParser(config);
        lombokLogModel = new LombokLogModel(solver);
        lombokBuilderModel = new LombokBuilderModel(solver);
        lombokConfiguration = new LombokConfiguration(root, noConfigValues);
        long parseStart = PhaseTimings.now();
        for (Path file : files) {
            lombokSettings.put(relative(file), lombokConfiguration.forSource(file));
            ParseResult<CompilationUnit> result = parser.parse(file);
            if (!result.isSuccessful() || result.getResult().isEmpty()) {
                ProgressEvents.parsed(file,null);
                for (Problem problem : result.getProblems()) {
                    int line = problem.getLocation().flatMap(t -> t.getBegin().getRange()).map(r -> r.begin.line).orElse(1);
                    diagnostic("JAVA_PARSE_ERROR", "Java 源码无法解析，未提取该文件。", object("file", relative(file), "startLine", line, "endLine", line));
                }
                continue;
            }
            // Keep the fresh parse validation. Framework model installation may already
            // have warmed an identical CU; reuse that canonical object only after validation.
            CompilationUnit cu = sourceAsts.pin(file, result.getResult().orElseThrow());
            ProgressEvents.parsed(file,cu);
            String pkg = cu.getPackageDeclaration().map(p -> p.getNameAsString() + ".").orElse("");
            for (TypeDeclaration<?> type : cu.getTypes()) indexType(type, pkg + type.getNameAsString(), relative(file));
        }
        PhaseTimings.add("production_parse_index_ms", parseStart);
        ProgressEvents.stage("symbol-linking","running");
        for (TypeInfo type : types.values()) {
            for (LombokBuilderModel.Problem problem : lombokBuilderModel.register(type.ast, lombokSettings.get(type.file), type.duplicate))
                diagnostic("LOMBOK_BUILDER_UNSUPPORTED", problem.reason(), evidence(type.file, problem.node()));
            if (LombokLogModel.loggerTypeName(type.ast).isPresent()) {
                LombokLogModel.Settings settings = logSettings(type.ast);
                if (settings == null) diagnostic("LOMBOK_CONFIG_UNSUPPORTED",
                        "Lombok logger configuration is unsupported; no generated logger field is assumed.", evidence(type.file, type.ast));
                else if (LombokLogModel.declaresField(type.ast, settings.fieldName())) diagnostic("LOMBOK_LOG_FIELD_CONFLICT",
                        "Lombok logger field already exists; no logger field is generated.", evidence(type.file, type.ast));
            }
            for (FieldDeclaration field : type.ast.getFields()) {
                if (!field.isStatic() && (generatedAccessor(type.ast, field, true) || generatedAccessor(type.ast, field, false)))
                    accessorOptions(type, field);
            }
        }
        if (!frameworkModels.isEmpty() && !files.isEmpty()) diagnostic("FRAMEWORK_SOURCE_ONLY_PRIOR",
                "Opt-in MyBatis-Plus 3.x / MPJ source-only library contracts used where source/JAR declarations are absent: " + String.join(", ", frameworkModels) + "; not a dependency-version or runtime verification.",
                object("file", relative(files.first()), "startLine", 1, "endLine", 1));
        Map<String, TypeDeclaration<?>> mapperSources = new TreeMap<>();
        Set<String> duplicateSources = new TreeSet<>();
        for (TypeInfo type : types.values()) {
            mapperSources.put(type.name, type.ast);
            if (type.duplicate) duplicateSources.add(type.name);
        }
        overloadIndependentMapperAccess = new OverloadIndependentMapperAccess(mapperSources, duplicateSources);
        @SuppressWarnings("unchecked")
        List<String> scanRoots = (List<String>) map(input.get("source")).get("scanRoots");
        input = JobEntrypoints.discover(input, scanRoots, mapperSources, duplicateSources, rules);
        seedCached("production");
        List<Map<String, Object>> inputNodes = maps(input.get("nodes"));
        Map<String, String> rekeys = new HashMap<>();
        for (Map<String, Object> node : inputNodes) {
            if (!"symbol".equals(node.get("kind"))) {
                nodes.put((String) node.get("id"), new LinkedHashMap<>(node));
                continue;
            }
            String old = (String) node.get("id");
            List<MethodInfo> candidates = oldIds.getOrDefault(old, List.of());
            Map<String, Object> previousEvidence = map(node.get("evidence"));
            List<MethodInfo> exact = candidates.stream().filter(m -> m.file.equals(previousEvidence.get("file"))
                    && m.evidence().get("startLine").equals(previousEvidence.get("startLine"))).toList();
            if (exact.size() != 1) throw new IOException("Handler declaration is not uniquely covered by source-roots: " + old);
            MethodInfo handler = exact.get(0);
            rekeys.put(old, handler.id());
            enqueue(handler);
        }
        for (Map<String, Object> edge : maps(input.get("edges"))) {
            Map<String, Object> copied = new LinkedHashMap<>(edge);
            copied.put("from", rekeys.getOrDefault((String) edge.get("from"), (String) edge.get("from")));
            copied.put("to", rekeys.getOrDefault((String) edge.get("to"), (String) edge.get("to")));
            addExistingEdge(copied);
        }
        for (Map<String, Object> d : maps(input.get("diagnostics"))) diagnostics.add(new LinkedHashMap<>(d));
        drainMethods();
        if (allMethods) {
            // Finish the historical reachable graph first, preserving its resolver/cache order.
            for (TypeInfo type : List.copyOf(types.values())) {
                if (type.duplicate || type.testSource) continue;
                for (MethodInfo method : type.methods) enqueue(method);
                inventoryTable(type);
            }
            drainMethods();
        }
        Map<String, Object> output = new LinkedHashMap<>(input);
        Map<String, Object> source = new LinkedHashMap<>(map(input.get("source")));
        source.put("sourceRoots", new ArrayList<>(sourceRoots));
        if (!lombokConfiguration.sources().isEmpty()) source.put("lombokConfigs", lombokConfiguration.sources());
        output.put("source", source);
        output.put("nodes", new ArrayList<>(nodes.values()));
        edges.values().removeIf(edge -> edge.kind.equals("registers")
                && (invalidSymbolIds.contains(edge.from) || invalidSymbolIds.contains(edge.to)));
        for (Edge edge : edges.values()) if (invalidSymbolIds.contains(edge.from) || invalidSymbolIds.contains(edge.to)) {
            edge.certainty = "unresolved";
            if (edge.kind.equals("handled_by")) {
                Map<String, Object> entrypoint = nodes.get(edge.from);
                if (entrypoint != null) entrypoint.put("certainty", "unresolved");
            }
        }
        output.put("edges", edges.values().stream().map(Edge::json).toList());
        diagnostics.sort(Comparator.comparing((Map<String, Object> d) -> (String) map(d.get("evidence")).get("file"))
                .thenComparingInt(d -> ((Number) map(d.get("evidence")).get("startLine")).intValue())
                .thenComparing(d -> (String) d.get("code")).thenComparing(d -> (String) d.get("message"))
                .thenComparingInt(d -> ((Number) map(d.get("evidence")).get("endLine")).intValue())
                .thenComparing(d -> Objects.toString(d.get("expression"), ""))
                .thenComparing(d -> Objects.toString(d.get("reason"), "")));
        output.put("diagnostics", new ArrayList<>(new LinkedHashSet<>(diagnostics)));
        return new AnalysisResult(output, new Metrics(totalCalls, resolvedCalls, lombokAccessorCalls, unresolvedCalls));
    }

    private static final Set<String> JUNIT_TESTS = Set.of("org.junit.jupiter.api.Test",
            "org.junit.jupiter.params.ParameterizedTest", "org.junit.jupiter.api.RepeatedTest");

    private AnalysisResult withTests(TestSources.Inputs inputs, AnalysisResult production) throws IOException {
        // Test registration changes the solver universe; production negatives cannot cross it.
        implementationAncestorNames.clear();
        implementationAncestorNameCharacters = 0;
        sourceParentNames.clear();
        sourceParentNameCharacters = 0;
        clearSourceSubtypeMemo();
        clearMapperEntityNames();
        // Snapshot serialized values, not mutable Edge objects. Enrichment may expose additional
        // overloads, but must never downgrade or otherwise rewrite the existing production graph.
        SortedMap<String, Map<String, Object>> frozenNodes = new TreeMap<>();
        for (Map<String, Object> node : maps(production.document().get("nodes")))
            frozenNodes.put((String) node.get("id"), new LinkedHashMap<>(node));
        SortedMap<String, Map<String, Object>> frozenEdges = new TreeMap<>();
        for (Map<String, Object> edge : maps(production.document().get("edges")))
            frozenEdges.put(edgeKey(edge), new LinkedHashMap<>(edge));
        ParserConfiguration config = new ParserConfiguration().setLanguageLevel(ParserConfiguration.LanguageLevel.JAVA_21)
                .setCharacterEncoding(StandardCharsets.UTF_8).setSymbolResolver(new JavaSymbolSolver(solver));
        JavaParser parser = new JavaParser(config);
        long parseStart = PhaseTimings.now();
        for (Path file : inputs.files()) {
            lombokSettings.put(relative(file), lombokConfiguration.forSource(file));
            ParseResult<CompilationUnit> result = parser.parse(file);
            if (!result.isSuccessful() || result.getResult().isEmpty()) {
                ProgressEvents.parsed(file,null);
                for (Problem problem : result.getProblems()) {
                    int line = problem.getLocation().flatMap(t -> t.getBegin().getRange()).map(r -> r.begin.line).orElse(1);
                    diagnostic("JAVA_PARSE_ERROR", "Java 源码无法解析，未提取该文件。", object("file", relative(file), "startLine", line, "endLine", line));
                }
                continue;
            }
            CompilationUnit unit = result.getResult().orElseThrow();
            ProgressEvents.parsed(file,unit);
            String pkg = unit.getPackageDeclaration().map(p -> p.getNameAsString() + ".").orElse("");
            for (TypeDeclaration<?> type : unit.getTypes()) indexType(type, pkg + type.getNameAsString(), relative(file), true);
        }
        PhaseTimings.add("test_parse_index_ms", parseStart);
        // A directory solver would widen narrow package authorizations or assume an incorrect
        // package base. Register only already-authorized ASTs; no test filesystem lookups occur.
        MemoryTypeSolver testSolver = new MemoryTypeSolver();
        solver.add(testSolver);
        for (TypeInfo type : types.values()) if (type.testSource && !type.duplicate) {
            try { testSolver.addDeclaration(type.name, type.resolve()); }
            catch (RuntimeException | StackOverflowError failure) {
                diagnostic("TEST_TYPE_UNRESOLVED", "Authorized test type could not be registered.", evidence(type.file, type.ast));
            }
            for (LombokBuilderModel.Problem problem : lombokBuilderModel.register(type.ast, lombokSettings.get(type.file), false))
                diagnostic("LOMBOK_BUILDER_UNSUPPORTED", problem.reason(), evidence(type.file, problem.node()));
        }
        seedCached("tests");
        mockOrigins = new MockOrigins(types.values().stream().filter(t -> t.testSource && !t.duplicate).map(t -> t.ast).toList());
        SortedMap<String, List<MethodInfo>> tests = new TreeMap<>();
        for (TypeInfo type : types.values()) if (type.testSource && !type.duplicate) {
            boolean inherited = type.ast instanceof ClassOrInterfaceDeclaration c && (!c.getExtendedTypes().isEmpty() || !c.getImplementedTypes().isEmpty());
            if (inherited) diagnostic("TEST_INHERITANCE_DECLARATION_ONLY",
                    "JUnit declarations retain their declaring type identity; inherited tests are not duplicated per subclass, and helpers use static declaration resolution.", evidence(type.file, type.ast));
            for (MethodInfo method : type.methods) {
                boolean recognized = method.ast.getAnnotations().stream().anyMatch(a -> JUNIT_TESTS.stream().anyMatch(n -> testAnnotation(a, n))
                        || allMethods && testAnnotation(a, "org.junit.Test"));
                if (recognized) tests.computeIfAbsent("test:" + type.name + "#" + method.ast.getNameAsString(), k -> new ArrayList<>()).add(method);
                else if (method.ast.getAnnotations().stream().anyMatch(a -> Set.of("Test", "ParameterizedTest", "RepeatedTest").contains(a.getName().getIdentifier())))
                    diagnostic("TEST_ANNOTATION_UNRESOLVED", "Annotation is not an established supported JUnit 5 identity; no test is inferred.", method.evidence());
            }
        }
        for (Map.Entry<String, List<MethodInfo>> entry : tests.entrySet()) {
            if (entry.getValue().size() != 1) {
                for (MethodInfo method : entry.getValue()) diagnostic("TEST_ID_COLLISION", "Overloaded JUnit declarations share a test identity; all colliding tests are skipped.", method.evidence());
                continue;
            }
            MethodInfo test = entry.getValue().get(0);
            nodes.put(entry.getKey(), object("id", entry.getKey(), "kind", "test", "className", test.type.name,
                    "methodName", test.ast.getNameAsString(), "evidence", test.evidence()));
            visitTest(entry.getKey(), test);
        }
        drainMethods();
        if (allMethods && !frameworkInference) {
            for (TypeInfo type : List.copyOf(types.values())) if (type.testSource && !type.duplicate)
                for (MethodInfo method : type.methods) enqueue(method);
            drainMethods();
        }
        SortedMap<String, Map<String, Object>> outputNodes = new TreeMap<>(nodes);
        outputNodes.putAll(frozenNodes);
        SortedMap<String, Map<String, Object>> outputEdges = new TreeMap<>();
        for (Edge edge : edges.values()) {
            if (edge.kind.equals("registers") && (invalidSymbolIds.contains(edge.from) || invalidSymbolIds.contains(edge.to))) continue;
            if (invalidSymbolIds.contains(edge.from) || invalidSymbolIds.contains(edge.to)) edge.certainty = "unresolved";
            Map<String, Object> serialized = edge.json();
            outputEdges.put(edgeKey(serialized), serialized);
        }
        outputEdges.putAll(frozenEdges);
        Map<String, Object> output = new LinkedHashMap<>(production.document());
        Map<String, Object> source = new LinkedHashMap<>(map(output.get("source")));
        source.remove("lombokConfigs");
        source.put("testRoots", inputs.roots());
        if (!lombokConfiguration.sources().isEmpty()) source.put("lombokConfigs", lombokConfiguration.sources());
        output.put("source", source);
        output.put("nodes", new ArrayList<>(outputNodes.values()));
        output.put("edges", new ArrayList<>(outputEdges.values()));
        sortDiagnostics();
        output.put("diagnostics", new ArrayList<>(new LinkedHashSet<>(diagnostics)));
        return new AnalysisResult(output, new Metrics(totalCalls, resolvedCalls, lombokAccessorCalls, unresolvedCalls));
    }

    private record TestVisit(MethodInfo method, Set<String> parameters, boolean mocked) { }
    private void visitTest(String testId, MethodInfo test) {
        if (AnalysisReuse.reused(test.file)) return;
        ArrayDeque<TestVisit> pending = new ArrayDeque<>();
        pending.add(new TestVisit(test, Set.of(), false));
        Set<String> traversed = new HashSet<>();
        while (!pending.isEmpty()) {
            TestVisit current = pending.removeFirst();
            MethodInfo caller = current.method();
            String context = caller.locationKey() + "\u0000" + current.mocked() + "\u0000" + new TreeSet<>(current.parameters());
            if (!traversed.add(context)) continue;
            for (MethodCallExpr call : calls(caller)) {
                ResolvedMethodDeclaration resolved = resolveCall(caller, call);
                if (resolved == null) continue;
                MethodInfo target = sourceMethod(resolved);
                if (target == null || target.type.duplicate) continue;
                boolean mocked = current.mocked() || mockOrigins.mockedCall(call, current.parameters());
                if (target.type.testSource) {
                    Set<String> parameters = new TreeSet<>();
                    for (int i = 0; i < call.getArguments().size(); i++) {
                        if (!mockOrigins.mocked(call.getArgument(i), current.parameters()) || target.ast.getParameters().isEmpty()) continue;
                        int p = Math.min(i, target.ast.getParameters().size() - 1);
                        parameters.add(MockOrigins.key(target.ast.getParameter(p)));
                    }
                    pending.add(new TestVisit(target, Set.copyOf(parameters), mocked));
                } else {
                    // This is the first production boundary. Descendants belong to the existing
                    // source call graph, never additional test->descendant exercises edges.
                    ensureUnique(target);
                    String key = testId + "\u0000" + target.id() + "\u0000exercises\u0000" + mocked;
                    Edge edge = edges.computeIfAbsent(key, k -> new Edge(testId, target.id(), "exercises", "derived", "certain"));
                    edge.mocked = mocked;
                    edge.add("certain", evidence(caller.file, call), null);
                    enqueue(target);
                }
            }
        }
    }

    private boolean testAnnotation(AnnotationExpr annotation, String name) {
        if (annotationMatches(annotation, name)) return true;
        if (!annotation.getNameAsString().equals(name.substring(name.lastIndexOf('.') + 1))) return false;
        try { annotation.resolve(); return false; }
        catch (RuntimeException | StackOverflowError ignored) {
            CompilationUnit unit = annotation.findCompilationUnit().orElseThrow();
            String simple = annotation.getNameAsString();
            String pkg = unit.getPackageDeclaration().map(p -> p.getNameAsString() + ".").orElse("");
            if (types.containsKey(pkg + simple) || unit.findAll(TypeDeclaration.class).stream().anyMatch(t -> t.getNameAsString().equals(simple))) return false;
            if (unit.getImports().stream().anyMatch(i -> !i.isStatic() && !i.isAsterisk() && i.getName().getIdentifier().equals(simple))) return false;
            List<ImportDeclaration> stars = unit.getImports().stream().filter(i -> !i.isStatic() && i.isAsterisk()).toList();
            return stars.size() == 1 && stars.get(0).getNameAsString().equals(name.substring(0, name.lastIndexOf('.')));
        }
    }
    private static String edgeKey(Map<String, Object> edge) {
        return edge.get("from") + "\u0000" + edge.get("to") + "\u0000" + edge.get("kind")
                + (edge.containsKey("mocked") ? "\u0000" + edge.get("mocked") : "");
    }
    private void sortDiagnostics() {
        diagnostics.sort(Comparator.comparing((Map<String, Object> d) -> (String) map(d.get("evidence")).get("file"))
                .thenComparingInt(d -> ((Number) map(d.get("evidence")).get("startLine")).intValue())
                .thenComparing(d -> (String) d.get("code")).thenComparing(d -> (String) d.get("message"))
                .thenComparingInt(d -> ((Number) map(d.get("evidence")).get("endLine")).intValue())
                .thenComparing(d -> Objects.toString(d.get("expression"), ""))
                .thenComparing(d -> Objects.toString(d.get("reason"), "")));
    }

    private LombokLogModel.Settings logSettings(TypeDeclaration<?> owner) {
        LombokConfiguration.Settings settings = lombokSettings.get(sourceFiles.get(owner));
        if (settings == null || !settings.valid("lombok.log.fieldName") || !settings.valid("lombok.log.fieldIsStatic")) return null;
        return new LombokLogModel.Settings(settings.logFieldName(), settings.booleanValue("lombok.log.fieldIsStatic").orElse(true));
    }

    private void indexType(TypeDeclaration<?> declaration, String name, String file) {
        indexType(declaration, name, file, false);
    }
    private void indexType(TypeDeclaration<?> declaration, String name, String file, boolean testSource) {
        clearSourceSubtypeMemo();
        clearMapperEntityNames();
        if (testSource && types.containsKey(name)) {
            if (types.get(name).testSource) for (TypeInfo existing : types.values())
                if (existing.name.equals(name) || existing.name.startsWith(name + ".")) existing.duplicate = true;
            diagnostic("SOURCE_TYPE_COLLISION", "Test source identity collides with an authorized source type; test declaration skipped.", evidence(file, declaration));
            return;
        }
        sourceFiles.put(declaration, file);
        TypeInfo type = new TypeInfo(name, file, declaration, testSource);
        TypeInfo prior = types.putIfAbsent(name, type);
        if (prior != null) {
            prior.duplicate = true;
            type.duplicate = true;
            diagnostic("SOURCE_TYPE_COLLISION", "Source type has multiple declarations.", evidence(file, declaration));
        }
        for (BodyDeclaration<?> member : declaration.getMembers()) {
            if (member instanceof MethodDeclaration method) {
                MethodInfo info = new MethodInfo(type, method);
                type.methods.add(info);
                locations.computeIfAbsent(location(name, method), k -> new ArrayList<>()).add(info);
                oldIds.computeIfAbsent(info.oldId(), k -> new ArrayList<>()).add(info);
            } else if (member instanceof TypeDeclaration<?> nested) indexType(nested, name + "." + nested.getNameAsString(), file, testSource);
        }
    }
    private void ensureUnique(MethodInfo method) {
        String key = method.type.name + "#" + method.ast.getNameAsString() + "/" + method.ast.getParameters().size();
        if (!checkedSignatures.add(key)) return;
        Map<String, MethodInfo> signatures = new HashMap<>();
        for (MethodInfo candidate : method.type.methods) {
            if (!candidate.ast.getNameAsString().equals(method.ast.getNameAsString())
                    || candidate.ast.getParameters().size() != method.ast.getParameters().size()) continue;
            MethodInfo previous = signatures.putIfAbsent(candidate.id(), candidate);
            if (candidate.type.duplicate || previous != null) {
                invalidSymbolIds.add(candidate.id());
                diagnostic("SYMBOL_ID_COLLISION", "Erased source method identity is not unique.", candidate.evidence());
            }
        }
    }
    private void enqueue(MethodInfo method) {
        ensureUnique(method);
        Map<String, Object> previous = nodes.get(method.id());
        if (previous == null || evidenceKey(method.evidence()).compareTo(evidenceKey(map(previous.get("evidence")))) < 0)
            nodes.put(method.id(), method.json());
        if (visited.add(method.locationKey())) queue.addLast(method);
    }
    private void drainMethods() {
        // Finish the pre-existing named-method traversal before asking the parser to
        // resolve newly exposed anonymous types. JavaParser caches overload inference;
        // an unrelated earlier callback must not rewrite established production facts.
        while (!queue.isEmpty() || !anonymousPending.isEmpty()) {
            if (!queue.isEmpty()) visit(queue.removeFirst());
            else registerAnonymousMethods(anonymousPending.removeFirst());
        }
    }

    private void visit(MethodInfo method) {
        if (method.type.duplicate) return;
        if (AnalysisReuse.reused(method.file)) {
            // Dispatch is whole-graph work: an unchanged interface may target an
            // uncached/new/changed implementing class. Do not freeze those links.
            if (method.type.isInterface() && !method.ast.isStatic() && !method.ast.isPrivate()
                    && (method.ast.getBody().isPresent() || !sql(method))) implementations(method);
            return;
        }
        if (method.ast.getBody().isEmpty()) {
            if (sql(method)) return;
            if (method.type.isInterface() && !method.ast.isStatic() && !method.ast.isPrivate()) implementations(method);
            return;
        }
        if (method.type.isInterface() && !method.ast.isStatic() && !method.ast.isPrivate()) implementations(method);
        anonymousPending.addLast(method);
        for (MethodCallExpr call : calls(method)) analyzeCall(method, call);
    }

    /** A lexical registration relation, never a claim that the callback is invoked. */
    private void registerAnonymousMethods(MethodInfo outer) {
        if (invalidSymbolIds.contains(outer.id())) return;
        List<ObjectCreationExpr> creations = outer.ast.findAll(ObjectCreationExpr.class).stream()
                .filter(c -> c.getAnonymousClassBody().isPresent())
                .filter(c -> c.findAncestor(MethodDeclaration.class).orElse(null) == outer.ast)
                .filter(c -> c.findAncestor(TypeDeclaration.class).orElse(null) == outer.type.ast)
                .sorted(Comparator.comparingInt((ObjectCreationExpr c) -> c.getBegin().orElseThrow().line)
                        .thenComparingInt(c -> c.getBegin().orElseThrow().column)).toList();
        int ordinal = 0;
        for (ObjectCreationExpr creation : creations) {
            if (AnonymousIdentity.enclosingAnonymous(creation) != outer.type.anonymous) {
                diagnostic("ANONYMOUS_INITIALIZER_NOT_ANALYZED", "Anonymous construction in an anonymous field or initializer has no analyzed enclosing method; registration is not inferred.", evidence(outer.file, creation));
                continue;
            }
            ordinal++;
            TypeInfo type = anonymousTypes.get(creation);
            if (type == null) {
                String name = AnonymousIdentity.owner(outer.type.name, outer.ast, ordinal);
                ObjectCreationExpr prior = anonymousNames.putIfAbsent(name, creation);
                if (types.containsKey(name) || prior != null && prior != creation) {
                    diagnostic("SYMBOL_ID_COLLISION", "Anonymous source type identity is not unique; registration skipped.", evidence(outer.file, creation));
                    continue;
                }
                type = new TypeInfo(name, outer.file, outer.type.ast, outer.type.testSource, creation);
                anonymousTypes.put(creation, type);
                for (BodyDeclaration<?> member : creation.getAnonymousClassBody().orElseThrow()) if (member instanceof MethodDeclaration declaration) {
                    MethodInfo callback = new MethodInfo(type, declaration);
                    type.methods.add(callback);
                    anonymousLocations.put(location(outer.file, declaration), callback);
                }
            }
            for (MethodInfo callback : type.methods) {
                ensureUnique(callback);
                if (invalidSymbolIds.contains(callback.id())) continue;
                enqueue(callback);
                edge(outer.id(), callback.id(), "registers", "certain", callback.evidence(), null);
                markCallbackTrigger(creation, callback, edges.get(outer.id() + "\u0000" + callback.id() + "\u0000registers"));
            }
        }
    }

    private void markCallbackTrigger(ObjectCreationExpr creation, MethodInfo callback, Edge registration) {
        if (frameworkRules.callbackRules().isEmpty() || !callback.paramsResolved || callback.ast.isStatic() || !callback.ast.isPublic()) return;
        List<FrameworkRules.CallbackRule> candidates = frameworkRules.callbackRules().stream()
                .filter(r -> r.valid() && r.method().equals(callback.ast.getNameAsString()) && r.paramTypes().equals(callback.params)).toList();
        if (candidates.isEmpty()) return;
        List<FrameworkRules.CallbackRule> matching;
        try {
            ResolvedType base = creation.getType().resolve();
            if (!base.isReferenceType()) return;
            List<ResolvedReferenceType> ancestry = new ArrayList<>();
            ancestry.add(base.asReferenceType());
            ancestry.addAll(base.asReferenceType().getAllAncestors());
            Map<String, ResolvedReferenceTypeDeclaration> interfaces = new HashMap<>();
            for (ResolvedReferenceType ancestor : ancestry) {
                TypeInfo source = types.get(ancestor.getQualifiedName());
                if (source != null && source.duplicate) throw new IllegalStateException("Ambiguous callback ancestry");
                ancestor.getTypeDeclaration().filter(ResolvedTypeDeclaration::isInterface)
                        .ifPresent(declaration -> interfaces.put(ancestor.getQualifiedName(), declaration));
            }
            matching = candidates.stream().filter(rule -> {
                ResolvedReferenceTypeDeclaration declaration = interfaces.get(rule.interfaceType());
                if (declaration == null) return false;
                return declaration.getAllMethods().stream().anyMatch(method ->
                        !method.getDeclaration().isStatic()
                                && (method.getDeclaration().accessSpecifier() == AccessSpecifier.PUBLIC
                                    || method.getDeclaration().accessSpecifier() == AccessSpecifier.NONE)
                                && method.getName().equals(rule.method())
                                && method.getNoParams() == rule.paramTypes().size()
                                && java.util.stream.IntStream.range(0, method.getNoParams())
                                    .allMatch(i -> erased(method.getParamType(i)).equals(rule.paramTypes().get(i))));
            }).toList();
        } catch (RuntimeException | StackOverflowError failure) {
            diagnostic("CALLBACK_TYPE_UNRESOLVED", "Anonymous callback interface could not be established; no trigger is inferred.", callback.evidence());
            return;
        }
        if (matching.size() > 1) {
            diagnostic("CALLBACK_RULE_AMBIGUOUS", "Multiple validated callback rules match; no trigger is inferred.", callback.evidence());
        } else if (matching.size() == 1) {
            registration.trigger = matching.get(0).trigger();
            registration.rule = "rule:" + matching.get(0).id();
        }
    }

    private static List<MethodCallExpr> calls(MethodInfo method) {
        return method.ast.findAll(MethodCallExpr.class).stream()
                .filter(c -> c.findAncestor(MethodDeclaration.class).orElse(null) == method.ast)
                .filter(c -> c.findAncestor(TypeDeclaration.class).orElse(null) == method.type.ast)
                .sorted(Comparator.comparingInt((MethodCallExpr c) -> c.getBegin().orElseThrow().line)
                        .thenComparingInt(c -> c.getBegin().orElseThrow().column)).toList();
    }
    private ResolvedMethodDeclaration resolveCall(MethodInfo caller, MethodCallExpr call) {
        totalCalls++;
        ResolvedMethodDeclaration resolved;
        try {
            try {
                resolved = validatedCallDeclaration(caller, call);
                resolved = validateGetterReferences(caller, call, resolved);
            }
            catch (RuntimeException | StackOverflowError original) {
                if (original instanceof GenericOverloadUnresolved) throw original;
                Optional<MethodUsage> assisted = resolveWithAccessorTypes(caller, call, 0);
                if (assisted.isPresent()) resolved = assisted.get().getDeclaration();
                else {
                    Optional<ResolvedMethodDeclaration> local = frameworkInference ? exactPrivateCall(caller,call) : Optional.empty();
                    if (local.isEmpty()) throw original;
                    resolved = local.get();
                }
            }
        }
        catch (RuntimeException | StackOverflowError failure) {
            if (lombokAccessor(caller, call).isPresent()) { lombokAccessorCalls++; return null; }
            if (lombokBuilder(caller, call, 0).isPresent()) { resolvedCalls++; return null; }
            unresolvedCalls++;
            boolean tableEstablished = !caller.type.testSource && overloadIndependentAccess(caller, call);
            String message = "Method call could not be resolved." + (tableEstablished
                    ? " Table access established by overload_independent resolution." : "");
            Map<String, Object> d = object("code", "CALL_UNRESOLVED", "message", message,
                    "evidence", evidence(caller.file, call), "expression", containsConfigurationPayload(call) ? "configuration operation (<contents omitted>)" : raw(call),
                    "reason", containsConfigurationPayload(call) ? "Configuration operation could not be resolved; contents omitted." : failureReason(caller, call, failure));
            diagnostics.add(d);
            return null;
        }
        resolvedCalls++;
        return resolved;
    }
    /** No counters or AST edits: later adapters must observe the same validated declaration. */
    private ResolvedMethodDeclaration validatedCallDeclaration(MethodInfo caller, MethodCallExpr call) {
        ResolvedMethodDeclaration declaration = validateGenericOverloads(caller, call, call.resolve());
        if (!invalidPrimitiveSelection(caller, call, declaration)) return declaration;
        return resolveWithAccessorTypes(caller, call, 0).map(MethodUsage::getDeclaration)
                .orElseThrow(() -> new com.github.javaparser.resolution.UnsolvedSymbolException(
                        "Primitive argument is incompatible with the receiver-bound formal parameter"));
    }

    private static final class GenericOverloadUnresolved extends RuntimeException {
        GenericOverloadUnresolved() { super("Ambiguous or unproven method-generic overload bounds"); }
    }

    /** JavaParser can choose between send(T extends A) and send(T extends B) in
     * HashSet order. For this direct method-variable overload family, prove all
     * upper bounds against the actual arguments instead of trusting that choice.
     * Unknown applicability and ties are diagnostics, never arbitrary call edges. */
    private ResolvedMethodDeclaration validateGenericOverloads(MethodInfo caller, MethodCallExpr call,
                                                               ResolvedMethodDeclaration selected) {
        if (selected.getTypeParameters().isEmpty() || selected.hasVariadicParameter()) return selected;
        TypeInfo owner = types.get(selected.declaringType().getQualifiedName());
        if (owner == null || owner.duplicate) return selected;
        List<ResolvedMethodDeclaration> family = new ArrayList<>();
        for (MethodInfo method : owner.methods) {
            if (!method.ast.getNameAsString().equals(selected.getName())
                    || method.ast.getParameters().size() != call.getArguments().size()
                    || method.ast.getTypeParameters().isEmpty()) continue;
            ResolvedMethodDeclaration candidate;
            try { candidate = method.ast.resolve(); }
            catch (RuntimeException | StackOverflowError unavailable) { return selected; }
            if (candidate.hasVariadicParameter()) continue;
            boolean direct = false, supported = true;
            for (int i = 0; i < candidate.getNumberOfParams(); i++) {
                ResolvedType formal = candidate.getParam(i).getType();
                if (formal.isTypeVariable() && candidate.getTypeParameters().stream()
                        .anyMatch(t -> t.getName().equals(formal.asTypeVariable().asTypeParameter().getName()))) direct = true;
                else if (!concreteParameter(formal)) supported = false;
            }
            if (direct && supported) family.add(candidate);
        }
        if (family.size() < 2 || family.stream().noneMatch(m -> m.toAst().equals(selected.toAst()))) return selected;
        List<ResolvedType> arguments = new ArrayList<>();
        for (var argument : call.getArguments()) arguments.add(expressionType(caller, argument, 0)
                .orElseThrow(GenericOverloadUnresolved::new));
        List<ResolvedMethodDeclaration> applicable = new ArrayList<>();
        try {
            for (ResolvedMethodDeclaration candidate : family) {
                boolean matches = true;
                for (int i = 0; i < arguments.size(); i++) {
                    ResolvedType formal = candidate.getParam(i).getType(), actual = boxedType(arguments.get(i));
                    if (formal.isTypeVariable()) {
                        for (var bound : formal.asTypeVariable().asTypeParameter().getBounds()) {
                            if (!bound.isExtends()) throw new GenericOverloadUnresolved();
                            if (!bound.getType().isAssignableBy(actual)) matches = false;
                        }
                    } else if (!formal.isAssignableBy(actual)) matches = false;
                }
                if (matches) applicable.add(candidate);
            }
        } catch (RuntimeException | StackOverflowError unknown) { throw new GenericOverloadUnresolved(); }
        if (applicable.size() != 1) throw new GenericOverloadUnresolved();
        return applicable.get(0);
    }

    /** Reject a solver result only when a concrete receiver binding proves it impossible.
     * Unbound/generic method parameters and incomplete ancestry are not negative evidence. */
    private boolean invalidPrimitiveSelection(MethodInfo caller, MethodCallExpr call, ResolvedMethodDeclaration declaration) {
        try {
            if (!declaration.getTypeParameters().isEmpty() || declaration.hasVariadicParameter()
                    || declaration.getNumberOfParams() != call.getArguments().size()) return false;
            for (int i = 0; i < call.getArguments().size(); i++) {
                Optional<ResolvedType> actual = expressionType(caller, call.getArgument(i), 0);
                if (actual.isEmpty() || !actual.get().isPrimitive()) continue;
                Optional<ResolvedType> formal = receiverBoundParameter(caller, call, declaration, i);
                if (formal.isPresent() && concreteParameter(formal.get())
                        && !formal.get().isAssignableBy(actual.get())
                        && !formal.get().isAssignableBy(boxedType(actual.get()))) return true;
            }
        } catch (RuntimeException | StackOverflowError unsupported) { /* Not a proof of inapplicability. */ }
        return false;
    }

    private Optional<ResolvedType> receiverBoundParameter(MethodInfo caller, MethodCallExpr call,
                                                         ResolvedMethodDeclaration declaration, int position) {
        ResolvedType written = declaration.getParam(position).getType();
        if (concreteParameter(written)) return Optional.of(written);
        Optional<ResolvedType> receiver = receiverType(caller, call);
        if (receiver.isEmpty() || !receiver.get().isReferenceType()) return Optional.empty();
        List<ResolvedReferenceType> ancestry = new ArrayList<>();
        ancestry.add(receiver.get().asReferenceType());
        ancestry.addAll(receiver.get().asReferenceType().getAllAncestors());
        String owner = declaration.declaringType().getQualifiedName();
        Map<String,ResolvedReferenceType> matching = new LinkedHashMap<>();
        for (ResolvedReferenceType base : ancestry) if (owner.equals(base.getQualifiedName())) matching.put(base.describe(), base);
        if (matching.size() != 1) return Optional.empty();
        return Optional.of(matching.values().iterator().next()
                .useThisTypeParametersOnTheGivenType(declaration.getParam(position).getType()));
    }

    private static boolean concreteParameter(ResolvedType type) {
        if (type.isPrimitive()) return true;
        if (type.isArray()) return concreteParameter(type.asArrayType().getComponentType());
        return type.isReferenceType() && type.asReferenceType().typeParametersValues().stream()
                .allMatch(CallChainAnalyzer::concreteParameter);
    }

    private ResolvedType boxedType(ResolvedType type) {
        return type.isPrimitive() ? new com.github.javaparser.resolution.model.typesystem.ReferenceTypeImpl(
                solver.solveType(type.asPrimitive().getBoxTypeQName())) : type;
    }

    private void analyzeCall(MethodInfo caller, MethodCallExpr call) {
        ResolvedMethodDeclaration resolved = resolveCall(caller, call);
        if (resolved == null) {
            if (frameworkInference) inferUniqueLocalCall(caller, call);
            return;
        }
        String declaring;
        try { declaring = resolved.declaringType().getQualifiedName(); }
        catch (RuntimeException failure) { return; }
        Optional<ResolvedType> receiver = receiverType(caller, call);
        if (receiver.isPresent() && receiver.get().isReferenceType()) {
            String receiverName = receiver.get().asReferenceType().getQualifiedName();
            TypeInfo receiverSource = types.get(receiverName);
            if (receiverSource != null && receiverSource.isInterface() && isMapperBase(declaring)
                    && (!operation(resolved.getName()).equals("unknown") || MAPPER_CONTRACTS.contains(declaring))) {
                Optional<MapperInfo> mapper = mapper(receiverSource);
                if (mapper.isPresent()) access(caller, mapper.get(), operation(resolved.getName()), "certain", evidence(caller.file, call));
            }
        }
        // These stable library identities are modeled as libraries even in source-only test stubs.
        if (declaring.startsWith("com.baomidou.mybatisplus.") || declaring.startsWith("org.apache.ibatis.")) return;
        if (modeledLogCalls.contains(call) && LombokLogModel.isLoggingLibraryType(declaring)) return;
        MethodInfo target = sourceMethod(resolved);
        if (target == null || target.type.duplicate || target.type.testSource && !allMethods) return;
        ensureUnique(target);
        edge(caller.id(), target.id(), "calls", "certain", evidence(caller.file, call), null);
        if (hasAnnotation(target.ast, "org.springframework.scheduling.annotation.Async"))
            edges.get(caller.id() + "\u0000" + target.id() + "\u0000calls").async = true;
        enqueue(target);
    }

    /** A missing ancestor cannot hide an exact, private declaration owned by this class.
     * No arity-only/assignable/varargs guess is allowed here. */
    private Optional<ResolvedMethodDeclaration> exactPrivateCall(MethodInfo caller,MethodCallExpr call) {
        if (caller.type.duplicate || caller.type.testSource) return Optional.empty();
        if (call.getScope().isPresent() && (!(call.getScope().get() instanceof ThisExpr self) || self.getTypeName().isPresent())) return Optional.empty();
        List<ResolvedMethodDeclaration> candidates=new ArrayList<>();
        for(MethodInfo target:caller.type.methods) {
            if(!target.ast.isPrivate() || !target.ast.getNameAsString().equals(call.getNameAsString()) || target.ast.getParameters().size()!=call.getArguments().size() || caller.ast.isStatic()&&!target.ast.isStatic())continue;
            try {
                boolean exact=true;
                for(int i=0;i<call.getArguments().size();i++) {
                    var parameter=target.ast.getParameter(i);
                    if(parameter.isVarArgs()){exact=false;break;}
                    var actual=expressionType(caller,call.getArgument(i),0);
                    if(actual.isEmpty() || !parameter.getType().resolve().describe().equals(actual.get().describe())){exact=false;break;}
                }
                if(exact)candidates.add(target.ast.resolve());
            } catch(RuntimeException|StackOverflowError unavailable) { /* Keep unresolved. */ }
        }
        return candidates.size()==1?Optional.of(candidates.get(0)):Optional.empty();
    }

    /** Opt-in source-bound fallback. Never selects an arbitrary receiver or an overloaded declaration. */
    private void inferUniqueLocalCall(MethodInfo caller, MethodCallExpr call) {
        if (caller.type.testSource || caller.type.duplicate) return;
        if (call.getScope().isPresent() && (!(call.getScope().get() instanceof ThisExpr self) || self.getTypeName().isPresent())) return;
        if (caller.type.ast instanceof ClassOrInterfaceDeclaration declaration && !declaration.getExtendedTypes().isEmpty()) return;
        List<MethodInfo> named = caller.type.methods.stream()
                .filter(m -> m.ast.getNameAsString().equals(call.getNameAsString())).toList();
        List<MethodInfo> candidates = named.stream()
                .filter(m -> m.ast.getParameters().size() == call.getArguments().size())
                .filter(m -> m.ast.getParameters().stream().noneMatch(p -> p.isVarArgs()))
                .filter(m -> !caller.ast.isStatic() || m.ast.isStatic()).toList();
        if (candidates.size() != 1 || named.stream().anyMatch(m -> m.ast.getParameters().stream().anyMatch(p -> p.isVarArgs()))) return;
        MethodInfo target = candidates.get(0);
        ensureUnique(target);
        if (invalidSymbolIds.contains(target.id())) return;
        edge(caller.id(), target.id(), "calls", "ambiguous", evidence(caller.file, call), null);
        diagnostic("SOURCE_UNIQUE_ARITY_INFERENCE", "Opt-in source-only inference: unique same-type declaration and arity; argument types were not fully resolved.", evidence(caller.file, call));
        enqueue(target);
    }

    /** Proves only table and operation, never an executable overload target. */
    private boolean overloadIndependentAccess(MethodInfo caller, MethodCallExpr call) {
        try {
            Optional<ResolvedType> receiver = receiverType(caller, call);
            if (receiver.isEmpty() || !receiver.get().isReferenceType()) return false;
            ResolvedReferenceType reference = receiver.get().asReferenceType();
            TypeInfo source = types.get(reference.getQualifiedName());
            if (source == null || source.duplicate || !source.isInterface()) return false;
            Optional<MapperInfo> mapper = mapper(source);
            if (mapper.isEmpty()) return false;
            var proof = overloadIndependentMapperAccess.resolve(reference, call.getNameAsString(), call.getArguments().size());
            if (proof.isEmpty()) return false;
            access(caller, mapper.get(), proof.get().operation(), "certain", evidence(caller.file, call));
            String key = caller.id() + "\u0000table:" + mapper.get().table() + "\u0000accesses";
            edges.get(key).candidates.addAll(proof.get().candidateMethods());
            return true;
        } catch (RuntimeException | StackOverflowError incomplete) { return false; }
    }

    private MethodInfo sourceMethod(ResolvedMethodDeclaration declaration) {
        try {
            Optional<Node> ast = declaration.toAst();
            MethodDeclaration method = null;
            if (ast.orElse(null) instanceof MethodDeclaration ordinary) method = ordinary;
            else if (ast.orElse(null) instanceof RecordDeclaration record) {
                // JavaParser exposes an implicit wrapper even when an explicit record
                // accessor overrides it. Join only that exact, authorized declaration.
                TypeInfo owner = types.get(declaration.declaringType().getQualifiedName());
                if (owner == null || owner.duplicate || !(owner.ast instanceof RecordDeclaration)
                        || record.getRange().isEmpty() || !record.getRange().equals(owner.ast.getRange())) return null;
                Optional<Path> stored = record.findCompilationUnit().flatMap(CompilationUnit::getStorage)
                        .map(CompilationUnit.Storage::getPath);
                if (stored.isEmpty() || !stored.get().toAbsolutePath().normalize().equals(root.resolve(owner.file).normalize()))
                    return null;
                method = SourceRecordAccessors.explicit(declaration, record).orElse(null);
            }
            if (method != null) {
                List<MethodInfo> found = locations.getOrDefault(location(declaration.declaringType().getQualifiedName(), method), List.of());
                if (found.size() == 1) return found.get(0);
                // Anonymous declaring names from the solver are not stable IDs. Join only an
                // exact, already-authorized declaration location, never a guessed method name.
                Optional<Path> source = method.findCompilationUnit().flatMap(CompilationUnit::getStorage).map(CompilationUnit.Storage::getPath);
                if (source.isPresent()) {
                    Path path = source.get().toAbsolutePath().normalize();
                    if (path.startsWith(root)) return anonymousLocations.get(location(relative(path), method));
                }
            }
        } catch (RuntimeException | StackOverflowError ignored) { }
        return null;
    }

    private void implementations(MethodInfo method) {
        ResolvedMethodDeclaration declaration;
        try { declaration = method.ast.resolve(); }
        catch (RuntimeException | StackOverflowError failure) {
            if (method.ast.getBody().isEmpty()) diagnostic("INTERFACE_IMPLEMENTATION_MISSING", "No source implementation was resolved.", method.evidence());
            else diagnostic("INTERFACE_IMPLEMENTATION_INCOMPLETE", "Source implementation resolution is incomplete.", method.evidence());
            return;
        }
        List<Implementation> found = new ArrayList<>();
        boolean incomplete = false;
        for (TypeInfo candidate : types.values()) {
            if (candidate.testSource || !candidate.isConcrete()) continue;
            implementationCandidateVisits++;
            if (implementationCandidateVisits % 128 == 0) reportImplementationMetrics();
            boolean knownRelated = sourceSubtype(candidate, method.type.name);
            if (candidate.duplicate) { if (knownRelated) incomplete = true; continue; }
            Set<String> ancestorNames = implementationAncestorNames.get(candidate);
            if (ancestorNames != null && !ancestorNames.contains(method.type.name)) {
                implementationAncestorNegativeHits++;
                if (knownRelated) incomplete = true;
                continue;
            }
            try {
                ResolvedReferenceTypeDeclaration concrete = candidate.resolve();
                List<ResolvedReferenceType> ancestors;
                implementationAncestorAttempts++;
                try { ancestors = concrete.getAllAncestors(); }
                catch (RuntimeException | StackOverflowError failure) {
                    implementationAncestorFailures++;
                    throw failure;
                }
                Optional<ResolvedReferenceType> ancestor = ancestors.stream()
                        .filter(a -> a.getQualifiedName().equals(method.type.name)).findFirst();
                if (ancestor.isEmpty()) {
                    rememberImplementationAncestorNames(candidate, ancestors);
                    if (knownRelated) incomplete = true;
                    continue;
                }
                // The interface signature is substituted in the concrete class's generic context.
                List<MethodUsage> contracts = ancestor.get().getDeclaredMethods().stream()
                        .filter(u -> u.getName().equals(declaration.getName()) && u.getNoParams() == declaration.getNumberOfParams())
                        .filter(u -> sameDeclaration(u.getDeclaration(), declaration)).toList();
                if (contracts.size() != 1) { incomplete = true; continue; }
                MethodUsage contract = contracts.get(0);
                List<MethodUsage> matching = concrete.getAllMethods().stream()
                        .filter(u -> !u.getDeclaration().isAbstract() && !u.getDeclaration().isStatic())
                        .filter(u -> u.getDeclaration().accessSpecifier() == AccessSpecifier.PUBLIC
                                || u.getDeclaration().accessSpecifier() == AccessSpecifier.NONE && u.getDeclaration().declaringType().isInterface())
                        .filter(u -> sameParams(u, contract)).toList();
                MethodUsage chosen = mostSpecific(matching, concrete);
                if (chosen == null) { incomplete = true; continue; }
                MethodInfo implementation = sourceMethod(chosen.getDeclaration());
                if (implementation != null) {
                    ensureUnique(implementation);
                    if (invalidSymbolIds.contains(implementation.id())) incomplete = true;
                    found.add(new Implementation(candidate.name, implementation));
                } else incomplete = true;
            } catch (RuntimeException | StackOverflowError ignored) {
                if (knownRelated) incomplete = true;
            }
        }
        reportImplementationMetrics();
        if (incomplete) diagnostic("INTERFACE_IMPLEMENTATION_INCOMPLETE", "Source implementation resolution is incomplete.", method.evidence());
        if (found.isEmpty()) {
            if (method.ast.getBody().isEmpty()) diagnostic("INTERFACE_IMPLEMENTATION_MISSING", "No source implementation was resolved.", method.evidence());
            return;
        }
        found.sort(Comparator.comparing(Implementation::className));
        String certainty = found.size() == 1 && !incomplete ? "certain" : "ambiguous";
        for (Implementation implementation : found) {
            MethodInfo target = implementation.method();
            // Inherited defaults count toward candidate multiplicity but do not create self cycles.
            if (target.locationKey().equals(method.locationKey())) continue;
            edge(method.id(), target.id(), "implemented_by", certainty, target.evidence(), null);
            enqueue(target);
        }
    }
    private void reportImplementationMetrics() {
        ProgressEvents.symbolMetrics(implementationCandidateVisits, implementationAncestorAttempts,
                implementationAncestorFailures, implementationAncestorNegativeHits, sourceSubtypeMemoHits);
    }

    /** Called only after the original findFirst exhausted ancestry without a match or exception. */
    private void rememberImplementationAncestorNames(TypeInfo candidate, List<ResolvedReferenceType> ancestors) {
        if (implementationAncestorNames.containsKey(candidate)
                || implementationAncestorNames.size() >= MAX_ANCESTOR_NAME_CACHE_TYPES
                || implementationAncestorNameCharacters >= MAX_ANCESTOR_NAME_CACHE_CHARACTERS) return;
        try {
            if (ancestors.size() > MAX_ANCESTOR_NAMES_PER_TYPE) return;
            Set<String> names = new HashSet<>();
            int characters = 0;
            for (ResolvedReferenceType ancestor : ancestors) {
                String name = ancestor.getQualifiedName();
                if (name == null) return;
                if (names.add(name)) {
                    // Check before addition to keep even pathological name lengths overflow-safe.
                    if (name.length() > MAX_ANCESTOR_NAME_CACHE_CHARACTERS
                            - implementationAncestorNameCharacters - characters) return;
                    characters += name.length();
                }
            }
            implementationAncestorNames.put(candidate, Set.copyOf(names));
            implementationAncestorNameCharacters += characters;
        } catch (RuntimeException | StackOverflowError ignored) {
            // Collection is optional: a failure must not change the original empty-match outcome.
        }
    }

    /** Cache only successful parent names within a fixed solver universe, not DFS or fallback results. */
    private String resolvedSourceParentName(com.github.javaparser.ast.type.ClassOrInterfaceType parent) {
        String cached = sourceParentNames.get(parent);
        if (cached != null) return cached;
        String name = parent.resolve().asReferenceType().getQualifiedName();
        if (name != null && sourceParentNames.size() < MAX_SOURCE_PARENT_NAME_CACHE_ENTRIES
                && name.length() <= MAX_SOURCE_PARENT_NAME_CACHE_CHARACTERS - sourceParentNameCharacters) {
            sourceParentNames.put(parent, name);
            sourceParentNameCharacters += name.length();
        }
        return name;
    }

    private void clearSourceSubtypeMemo() {
        sourceSubtypeMemo.clear();
        sourceSubtypeMemoTarget = null;
    }

    // Memoize only fresh-seen roots: recursive false results depend on the current cycle path.
    private boolean sourceSubtype(TypeInfo candidate, String target) {
        if (!Objects.equals(sourceSubtypeMemoTarget, target)) {
            clearSourceSubtypeMemo();
            sourceSubtypeMemoTarget = target;
        }
        Boolean cached = sourceSubtypeMemo.get(candidate);
        if (cached != null) {
            sourceSubtypeMemoHits++;
            return cached;
        }
        boolean[] resolvedPath = { true };
        boolean related = sourceSubtype(candidate, target, new HashSet<>(), resolvedPath);
        if (resolvedPath[0] && sourceSubtypeMemo.size() < MAX_SOURCE_SUBTYPE_MEMO_ENTRIES)
            sourceSubtypeMemo.put(candidate, related);
        return related;
    }

    // This fallback is used only to make uncertainty MORE conservative, never to select a target.
    private boolean sourceSubtype(TypeInfo candidate, String target, Set<String> seen, boolean[] resolvedPath) {
        if (!seen.add(candidate.name)) return false;
        if (candidate.name.equals(target)) return true;
        List<com.github.javaparser.ast.type.ClassOrInterfaceType> parents = new ArrayList<>();
        if (candidate.ast instanceof ClassOrInterfaceDeclaration c) {
            parents.addAll(c.getExtendedTypes()); parents.addAll(c.getImplementedTypes());
        } else if (candidate.ast instanceof RecordDeclaration r) parents.addAll(r.getImplementedTypes());
        else if (candidate.ast instanceof EnumDeclaration e) parents.addAll(e.getImplementedTypes());
        else return false;
        for (com.github.javaparser.ast.type.ClassOrInterfaceType parent : parents) {
            String name = null;
            try { name = resolvedSourceParentName(parent); }
            catch (RuntimeException | StackOverflowError ignored) {
                resolvedPath[0] = false;
                String written = parent.getNameWithScope();
                if (types.containsKey(written)) name = written;
                else {
                    CompilationUnit cu = candidate.ast.findCompilationUnit().orElseThrow();
                    List<String> exact = cu.getImports().stream().filter(i -> !i.isStatic() && !i.isAsterisk()
                            && i.getName().getIdentifier().equals(parent.getNameAsString())).map(ImportDeclaration::getNameAsString).toList();
                    String local = cu.getPackageDeclaration().map(p -> p.getNameAsString() + ".").orElse("") + written;
                    if (exact.size() == 1) name = exact.get(0);
                    else if (types.containsKey(local)) name = local;
                }
            }
            if (target.equals(name)) return true;
            TypeInfo next = name == null ? null : types.get(name);
            if (next != null && sourceSubtype(next, target, seen, resolvedPath)) return true;
        }
        return false;
    }
    private static boolean sameDeclaration(ResolvedMethodDeclaration a, ResolvedMethodDeclaration b) {
        return a.declaringType().getQualifiedName().equals(b.declaringType().getQualifiedName())
                && a.getSignature().equals(b.getSignature());
    }
    private static boolean sameParams(MethodUsage a, MethodUsage b) {
        if (!a.getName().equals(b.getName()) || a.getNoParams() != b.getNoParams()) return false;
        for (int i = 0; i < a.getNoParams(); i++) if (!erased(a.getParamType(i)).equals(erased(b.getParamType(i)))) return false;
        return true;
    }
    private MethodUsage mostSpecific(List<MethodUsage> methods, ResolvedReferenceTypeDeclaration concrete) {
        if (methods.isEmpty()) return null;
        Map<String, Integer> distance = new HashMap<>();
        ArrayDeque<ResolvedReferenceTypeDeclaration> q = new ArrayDeque<>();
        q.add(concrete); distance.put(concrete.getQualifiedName(), 0);
        while (!q.isEmpty()) {
            ResolvedReferenceTypeDeclaration at = q.removeFirst();
            int next = distance.get(at.getQualifiedName()) + 1;
            for (ResolvedReferenceType ancestor : at.getAncestors(true)) {
                if (!distance.containsKey(ancestor.getQualifiedName()) && ancestor.getTypeDeclaration().isPresent()) {
                    distance.put(ancestor.getQualifiedName(), next); q.addLast(ancestor.getTypeDeclaration().orElseThrow());
                }
            }
        }
        int minimum = methods.stream().mapToInt(m -> distance.getOrDefault(m.declaringType().getQualifiedName(), Integer.MAX_VALUE)).min().orElseThrow();
        List<MethodUsage> best = methods.stream().filter(m -> distance.getOrDefault(m.declaringType().getQualifiedName(), Integer.MAX_VALUE) == minimum).toList();
        if (best.size() == 1) return best.get(0);
        // getAllMethods also retains both record-accessor wrappers. Equal distance
        // is not ambiguity if every candidate joins the SAME real source method.
        // Unknown/external methods or genuinely distinct declarations stay ambiguous.
        MethodInfo canonical = null;
        for (MethodUsage candidate : best) {
            MethodInfo source = sourceMethod(candidate.getDeclaration());
            if (source == null || source.type.duplicate
                    || canonical != null && !canonical.locationKey().equals(source.locationKey())) return null;
            canonical = source;
        }
        return canonical == null ? null : best.get(0);
    }
    private record Implementation(String className, MethodInfo method) { }

    private Optional<ResolvedType> receiverType(MethodInfo caller, MethodCallExpr call) {
        if (call.getScope().isEmpty()) {
            try { return Optional.of(new com.github.javaparser.resolution.model.typesystem.ReferenceTypeImpl(caller.type.resolve())); }
            catch (RuntimeException | StackOverflowError failure) { return Optional.empty(); }
        }
        return expressionType(caller, call.getScope().orElseThrow(), 0);
    }
    private Optional<ResolvedType> expressionType(MethodInfo caller, Expression expression, int depth) {
        Optional<ResolvedType> cached = expressionTypes.get(expression);
        if (cached != null) return cached;
        if (depth > MAX_MODELED_EXPRESSION_DEPTH || !expressionsInProgress.add(expression)) return Optional.empty();
        Optional<ResolvedType> result;
        try {
            try {
                if (expression instanceof MethodCallExpr call && needsGetterReferenceValidation(call))
                    result = resolveWithGetterReferences(caller, call, depth + 1).map(MethodUsage::returnType);
                else result = Optional.of(expression.calculateResolvedType());
            }
            catch (RuntimeException | StackOverflowError failure) {
                if (expression instanceof EnclosedExpr enclosed) result = expressionType(caller, enclosed.getInner(), depth + 1);
                else if (expression instanceof MethodCallExpr call) {
                    Optional<ResolvedType> accessor = lombokAccessor(caller, call, depth + 1);
                    result = accessor.isPresent() ? accessor : resolveWithAccessorTypes(caller, call, depth + 1).map(MethodUsage::returnType);
                    if (result.isEmpty()) result = lombokBuilder(caller, call, depth + 1).flatMap(LombokBuilderModel.Call::type);
                } else result = lombokLogModel.expressionType(expression, caller.type.ast, this::logSettings);
                if (result.isEmpty() && frameworkInference) result=ownSourceValueType(caller,expression);
            }
            expressionTypes.put(expression, result);
            return result;
        } finally { expressionsInProgress.remove(expression); }
    }
    private Optional<ResolvedType> ownSourceValueType(MethodInfo caller,Expression expression) {
        if(caller.type.duplicate)return Optional.empty();
        String name;
        if(expression instanceof NameExpr value) {
            name=value.getNameAsString();
            var parameters=caller.ast.getParameters().stream().filter(p->p.getNameAsString().equals(name)).toList();
            if(parameters.size()==1)try{return Optional.of(parameters.get(0).getType().resolve());}catch(RuntimeException|StackOverflowError unavailable){return Optional.empty();}
            // A local declaration anywhere in the method is a conservative shadowing veto.
            if(caller.ast.findAll(VariableDeclarator.class).stream().anyMatch(v->v.getNameAsString().equals(name)))return Optional.empty();
        } else if(expression instanceof FieldAccessExpr value && value.getScope() instanceof ThisExpr self && self.getTypeName().isEmpty())name=value.getNameAsString();
        else return Optional.empty();
        var fields=caller.type.ast.getFields().stream().flatMap(f->f.getVariables().stream()).filter(v->v.getNameAsString().equals(name)).toList();
        if(fields.size()!=1)return Optional.empty();
        try{return Optional.of(fields.get(0).getType().resolve());}catch(RuntimeException|StackOverflowError unavailable){return Optional.empty();}
    }

    private Optional<LombokBuilderModel.Call> lombokBuilder(MethodInfo caller, MethodCallExpr call, int depth) {
        if (depth > MAX_MODELED_EXPRESSION_DEPTH) return Optional.empty();
        return lombokBuilderModel.call(call, caller.type.ast, expression -> expressionType(caller, expression, depth + 1));
    }

    /** Feed proven generated-member types back to the original solver, which still selects the overload. */
    private Optional<MethodUsage> resolveWithAccessorTypes(MethodInfo caller, MethodCallExpr call, int depth) {
        if (depth > MAX_MODELED_EXPRESSION_DEPTH) return Optional.empty();
        if (call.getArguments().stream().anyMatch(Expression::isMethodReferenceExpr)) {
            Optional<MethodUsage> reference = resolveWithGetterReferences(caller, call, depth + 1);
            if (reference.isPresent()) return reference;
        }
        List<ResolvedType> arguments = new ArrayList<>();
        boolean modeled = false;
        for (Expression argument : call.getArguments()) {
            try { arguments.add(argument.calculateResolvedType()); }
            catch (RuntimeException | StackOverflowError failure) {
                Optional<ResolvedType> type = expressionType(caller, argument, depth + 1);
                if (type.isEmpty() || type.get().isVoid()) return Optional.empty();
                arguments.add(type.get()); modeled = true;
            }
        }
        MethodCallExpr probe = call;
        try {
            if (call.getScope().isPresent()) {
                Expression scope = call.getScope().orElseThrow();
                try { scope.calculateResolvedType(); }
                catch (RuntimeException | StackOverflowError failure) {
                    Optional<ResolvedType> type = expressionType(caller, scope, depth + 1);
                    if (type.isEmpty()) {
                        // A class-name scope is not a value expression. Preserve the solver's static context.
                        try {
                            if (!com.github.javaparser.symbolsolver.javaparsermodel.JavaParserFactory.getContext(call, solver)
                                    .solveType(scope.toString()).isSolved()) return Optional.empty();
                        } catch (RuntimeException | StackOverflowError ignored) { return Optional.empty(); }
                    } else {
                        if (!type.get().isReferenceType()) return Optional.empty();
                        Expression logScope = scope;
                        while (logScope instanceof EnclosedExpr enclosed) logScope = enclosed.getInner();
                        if (lombokLogModel.expressionType(logScope, caller.type.ast, this::logSettings).isPresent()
                                || logScope instanceof MethodCallExpr nested && modeledLogCalls.contains(nested)) modeledLogCalls.add(call);
                        try {
                            ParseResult<Type> parsed = new JavaParser().parseType(type.get().describe());
                            if (!parsed.isSuccessful() || parsed.getResult().isEmpty()) return Optional.empty();
                            probe = call.clone();
                            probe.setScope(new EnclosedExpr(new CastExpr(parsed.getResult().orElseThrow(), new NullLiteralExpr())));
                            probe.setParentNode(call.getParentNode().orElseThrow());
                            modeled = true;
                        } catch (RuntimeException | StackOverflowError ignored) { return Optional.empty(); }
                    }
                }
            }
            if (modeled) {
                try {
                    Optional<MethodUsage> assisted = com.github.javaparser.symbolsolver.javaparsermodel.JavaParserFactory.getContext(probe, solver)
                            .solveMethodAsUsage(call.getNameAsString(), new ArrayList<>(arguments));
                    if (assisted.isPresent() && !invalidPrimitiveSelection(caller, call, assisted.get().getDeclaration())) return assisted;
                } catch (RuntimeException | StackOverflowError ignored) { /* Try proven boxing below. */ }
            }
            return resolveWithBoxedArguments(caller, call, probe, arguments);
        } finally {
            // setParentNode also registers a child: remove the temporary context clone on every exit.
            if (probe != call) probe.setParentNode(null);
        }
    }
    /** Retry the original overload solver with real JDK boxes, never a cast or guessed target.
     * Null/unknown/varargs/unbound formals remain unresolved. The chosen declaration must
     * accept every original argument, and at least one reference formal must need boxing. */
    private Optional<MethodUsage> resolveWithBoxedArguments(MethodInfo caller, MethodCallExpr call,
                                                           MethodCallExpr probe, List<ResolvedType> arguments) {
        if (arguments.stream().noneMatch(ResolvedType::isPrimitive)
                || arguments.stream().anyMatch(t -> t.isNull() || t.isVoid() || t.isTypeVariable() || t.isWildcard())) return Optional.empty();
        try {
            List<ResolvedType> boxed = arguments.stream().map(this::boxedType).toList();
            // MethodCallExprContext mutates its input; keep the proven boxes separate.
            Optional<MethodUsage> selected = com.github.javaparser.symbolsolver.javaparsermodel.JavaParserFactory.getContext(probe, solver)
                    .solveMethodAsUsage(call.getNameAsString(), new ArrayList<>(boxed));
            if (selected.isEmpty()) return Optional.empty();
            ResolvedMethodDeclaration declaration = selected.get().getDeclaration();
            if (declaration.hasVariadicParameter() || declaration.getNumberOfParams() != arguments.size()) return Optional.empty();
            boolean neededBox = false;
            for (int i = 0; i < arguments.size(); i++) {
                Optional<ResolvedType> formal = receiverBoundParameter(caller, call, declaration, i);
                if (formal.isEmpty() || !concreteParameter(formal.get())) return Optional.empty();
                ResolvedType actual = arguments.get(i);
                if (actual.isPrimitive() && formal.get().isReferenceType()) {
                    if (!formal.get().isAssignableBy(boxed.get(i))) return Optional.empty();
                    neededBox = true;
                } else if (!formal.get().isAssignableBy(actual)) return Optional.empty();
            }
            return neededBox ? selected : Optional.empty();
        } catch (RuntimeException | StackOverflowError ambiguityOrUnsupported) { return Optional.empty(); }
    }

    private record GetterReference(ResolvedReferenceType receiver, ResolvedType result) { }

    /** Declaration-only resolution can succeed without checking a method-reference body. */
    private ResolvedMethodDeclaration validateGetterReferences(MethodInfo caller, MethodCallExpr call,
                                                               ResolvedMethodDeclaration resolved) {
        if (!needsGetterReferenceValidation(call)) return resolved;
        return resolveWithGetterReferences(caller, call, 0).map(MethodUsage::getDeclaration)
                .orElseThrow(() -> new com.github.javaparser.resolution.UnsolvedSymbolException("Unproven Lombok getter reference: " + call));
    }
    private boolean needsGetterReferenceValidation(MethodCallExpr call) {
        for (Expression argument : call.getArguments()) {
            if (!(argument instanceof MethodReferenceExpr reference)) continue;
            try { reference.resolve(); continue; }
            catch (RuntimeException | StackOverflowError ignored) { /* Native methods retain their original semantics. */ }
            if (!reference.getIdentifier().startsWith("get") && !reference.getIdentifier().startsWith("is")) continue;
            try {
                ResolvedType type;
                if (reference.getScope() instanceof TypeExpr scope) {
                    try { type = scope.getType().resolve(); }
                    catch (RuntimeException | StackOverflowError failure) { type = scope.calculateResolvedType(); }
                } else type = reference.getScope().calculateResolvedType();
                if (!type.isReferenceType()) continue;
                List<ResolvedReferenceType> hierarchy = new ArrayList<>();
                hierarchy.add(type.asReferenceType());
                hierarchy.addAll(type.asReferenceType().getAllAncestors());
                for (ResolvedReferenceType at : hierarchy) {
                    TypeInfo source = types.get(at.getQualifiedName());
                    if (source == null || source.duplicate) continue;
                    if (hasAnnotation(source.ast, "lombok.Data") || hasAnnotation(source.ast, "lombok.Getter")
                            || source.ast.getFields().stream().anyMatch(field -> annotation(field, "lombok.Getter").isPresent())) return true;
                }
            } catch (RuntimeException | StackOverflowError ignored) { /* Not a source Lombok candidate. */ }
        }
        return false;
    }

    /** A method reference has a structural input/output signature, not an invented Function target.
     * Replace only a positively proven getter with an equivalent typed lambda in a temporary context.
     * JavaParser still chooses the functional interface, generic substitutions and outer overload.
     */
    private Optional<MethodUsage> resolveWithGetterReferences(MethodInfo caller, MethodCallExpr call, int depth) {
        if (depth > MAX_MODELED_EXPRESSION_DEPTH) return Optional.empty();
        MethodCallExpr probe = call.clone();
        Map<Integer, GetterReference> references = new HashMap<>();
        try {
            for (int i = 0; i < call.getArguments().size(); i++) {
                Expression argument = call.getArgument(i);
                if (argument instanceof MethodReferenceExpr reference) {
                    Optional<GetterReference> getter = lombokGetterReference(caller, reference, depth + 1);
                    if (getter.isPresent()) {
                        GetterReference signature = getter.get();
                        ParseResult<Expression> lambda = new JavaParser().parseExpression("(" + signature.receiver().describe()
                                + " __traqenGetterReceiver) -> " + typedPlaceholder(signature.result()));
                        if (!lambda.isSuccessful() || lambda.getResult().isEmpty()) return Optional.empty();
                        probe.setArgument(i, lambda.getResult().orElseThrow());
                        references.put(i, signature);
                        continue;
                    }
                }
                try { argument.calculateResolvedType(); }
                catch (RuntimeException | StackOverflowError failure) {
                    Optional<ResolvedType> type = expressionType(caller, argument, depth + 1);
                    if (type.isEmpty() || type.get().isVoid()) return Optional.empty();
                    ParseResult<Expression> placeholder = new JavaParser().parseExpression(typedPlaceholder(type.get()));
                    if (!placeholder.isSuccessful() || placeholder.getResult().isEmpty()) return Optional.empty();
                    probe.setArgument(i, placeholder.getResult().orElseThrow());
                }
            }
            if (references.isEmpty()) return Optional.empty();
            if (call.getScope().isPresent()) {
                Expression scope = call.getScope().orElseThrow();
                try { scope.calculateResolvedType(); }
                catch (RuntimeException | StackOverflowError failure) {
                    Optional<ResolvedType> type = expressionType(caller, scope, depth + 1);
                    if (type.isPresent() && type.get().isReferenceType()) {
                        ParseResult<Expression> placeholder = new JavaParser().parseExpression(typedPlaceholder(type.get()));
                        if (!placeholder.isSuccessful() || placeholder.getResult().isEmpty()) return Optional.empty();
                        probe.setScope(placeholder.getResult().orElseThrow());
                    } else if (!com.github.javaparser.symbolsolver.javaparsermodel.JavaParserFactory.getContext(call, solver)
                            .solveType(scope.toString()).isSolved()) return Optional.empty();
                }
            }
            probe.setParentNode(call.getParentNode().orElseThrow());
            MethodUsage usage = com.github.javaparser.symbolsolver.javaparsermodel.JavaParserFacade.get(solver).solveMethodAsUsage(probe);
            // Static generic calls can retain the declaration's type variables in JavaParser's
            // lambda path. Instantiate only its already-selected SAM from the proven signature,
            // then hand all exact argument types back to the original overload/generic solver.
            List<ResolvedType> arguments = new ArrayList<>();
            for (int i = 0; i < probe.getArguments().size(); i++) {
                GetterReference signature = references.get(i);
                if (signature == null) { arguments.add(probe.getArgument(i).calculateResolvedType()); continue; }
                ResolvedType target = referenceTarget(usage, i);
                Optional<MethodUsage> functional = referenceFunction(target);
                if (functional.isEmpty()) return Optional.empty();
                MethodUsage sam = functional.get();
                var inference = new com.github.javaparser.resolution.logic.InferenceContext(solver);
                inference.addPair(referenceBound(sam.getParamType(0)), signature.receiver());
                ResolvedType output = referenceBound(sam.returnType());
                if (!output.isWildcard()) {
                    ResolvedType result = signature.result();
                    if (result.isPrimitive() && !output.isPrimitive()) result = new com.github.javaparser.resolution.model.typesystem.ReferenceTypeImpl(
                            solver.solveType(result.asPrimitive().getBoxTypeQName()));
                    inference.addPair(output, result);
                }
                arguments.add(inference.resolve(inference.addSingle(target)));
            }
            Optional<MethodUsage> inferred = com.github.javaparser.symbolsolver.javaparsermodel.JavaParserFactory.getContext(probe, solver)
                    .solveMethodAsUsage(call.getNameAsString(), arguments);
            if (inferred.isEmpty() || !sameDeclaration(usage.getDeclaration(), inferred.get().getDeclaration())) return Optional.empty();
            usage = inferred.get();
            // JavaParser's lambda inference does not validate explicit parameter types. Check the
            // selected SAM against both proven ends before accepting any graph fact.
            for (Map.Entry<Integer, GetterReference> entry : references.entrySet()) {
                Optional<MethodUsage> functional = referenceFunction(referenceTarget(usage, entry.getKey()));
                if (functional.isEmpty()) return Optional.empty();
                ResolvedType input = referenceBound(functional.get().getParamType(0));
                ResolvedType output = referenceBound(functional.get().returnType());
                if (output.isWildcard() && !output.asWildcard().isBounded()) output = new com.github.javaparser.resolution.model.typesystem.ReferenceTypeImpl(
                        solver.solveType("java.lang.Object"));
                if (input.isTypeVariable() || input.isWildcard() || output.isTypeVariable() || output.isWildcard()
                        || !entry.getValue().receiver().isAssignableBy(input)
                        || !output.isAssignableBy(entry.getValue().result())) return Optional.empty();
            }
            return Optional.of(usage);
        } catch (RuntimeException | StackOverflowError failure) { return Optional.empty(); }
        finally { probe.setParentNode(null); }
    }

    private static ResolvedType referenceTarget(MethodUsage usage, int position) {
        ResolvedType target = usage.getParamType(Math.min(position, usage.getNoParams() - 1));
        return usage.getDeclaration().hasVariadicParameter() && position >= usage.getNoParams() - 1
                ? target.asArrayType().getComponentType() : target;
    }
    private static ResolvedType referenceBound(ResolvedType type) {
        return type.isWildcard() && type.asWildcard().isBounded() ? type.asWildcard().getBoundedType() : type;
    }
    private static Optional<MethodUsage> referenceFunction(ResolvedType target) {
        if (!target.isReferenceType()) return Optional.empty();
        return com.github.javaparser.resolution.logic.FunctionalInterfaceLogic.getFunctionalMethod(target)
                .filter(sam -> sam.getNoParams() == 1)
                .map(sam -> sam.replaceParamType(0, target.asReferenceType().useThisTypeParametersOnTheGivenType(sam.getParamType(0)))
                        .replaceReturnType(target.asReferenceType().useThisTypeParametersOnTheGivenType(sam.returnType())));
    }

    private static String typedPlaceholder(ResolvedType type) {
        String value = type.isPrimitive() ? (type.asPrimitive() == ResolvedPrimitiveType.BOOLEAN ? "false" : "0") : "null";
        return "((" + type.describe() + ") " + value + ")";
    }

    private Optional<GetterReference> lombokGetterReference(MethodInfo caller, MethodReferenceExpr reference, int depth) {
        if (depth > MAX_MODELED_EXPRESSION_DEPTH || reference.getTypeArguments().filter(a -> !a.isEmpty()).isPresent()
                || !(reference.getScope() instanceof TypeExpr scope) || !scope.getType().isClassOrInterfaceType()) return Optional.empty();
        try {
            String written = scope.getType().asClassOrInterfaceType().getNameWithScope();
            String first = written.split("\\.", 2)[0];
            var context = com.github.javaparser.symbolsolver.javaparsermodel.JavaParserFactory.getContext(reference, solver);
            // The parser represents both Type::getter and value::getter as TypeExpr. An unknown
            // typed variable/parameter still shadows a type, and is not an unbound reference.
            if (context.localVariableDeclarationInScope(first).isPresent() || context.parameterDeclarationInScope(first).isPresent()
                    || context.typePatternExprInScope(first).isPresent() || context.solveSymbol(first).isSolved()) return Optional.empty();
            ResolvedType resolved = scope.getType().resolve();
            if (!resolved.isReferenceType()) return Optional.empty();
            ResolvedReferenceType receiver = resolved.asReferenceType();
            TypeInfo source = types.get(receiver.getQualifiedName());
            if (source == null || source.duplicate) return Optional.empty();
            // A real same-arity member (including inherited/private/static) is never a generated
            // getter, even when it is inaccessible or otherwise fails original resolution.
            if (source.resolve().getAllMethods().stream().anyMatch(m -> m.getName().equals(reference.getIdentifier()) && m.getNoParams() == 0))
                return Optional.empty();
            ParseResult<Expression> parsed = new JavaParser().parseExpression(typedPlaceholder(receiver));
            if (!parsed.isSuccessful() || parsed.getResult().isEmpty()) return Optional.empty();
            MethodCallExpr getter = new MethodCallExpr(parsed.getResult().orElseThrow(), reference.getIdentifier());
            try {
                getter.setParentNode(reference.getParentNode().orElseThrow());
                return lombokAccessor(caller, getter, depth + 1).filter(t -> !t.isVoid()).map(t -> new GetterReference(receiver, t));
            } finally { getter.setParentNode(null); }
        } catch (RuntimeException | StackOverflowError failure) { return Optional.empty(); }
    }

    private String failureReason(MethodInfo caller, MethodCallExpr call, Throwable failure) {
        String type = failure.getClass().getSimpleName();
        if (failure instanceof GenericOverloadUnresolved) return "AMBIGUOUS_CALL";
        if (type.contains("Ambigu")) return "AMBIGUOUS_CALL";
        if (call.getScope().isPresent() && receiverType(caller, call).isEmpty()) return "RECEIVER_TYPE_UNRESOLVED";
        for (Expression arg : call.getArguments()) {
            if (arg.isLambdaExpr() || arg.isMethodReferenceExpr()) continue;
            Optional<ResolvedType> argument = expressionType(caller, arg, 0);
            if (argument.isEmpty() || argument.get().isVoid()) return "ARGUMENT_TYPE_UNRESOLVED";
        }
        if (type.contains("Unsolved") || type.contains("MethodAmbiguity")) return "SYMBOL_UNSOLVED";
        if (failure instanceof UnsupportedOperationException) return "UNSUPPORTED_RESOLUTION";
        return "RESOLUTION_ERROR";
    }

    /** Only positively identified Lombok-generated ordinary field accessors are suppressed. */
    private Optional<ResolvedType> lombokAccessor(MethodInfo caller, MethodCallExpr call) { return lombokAccessor(caller, call, 0); }
    private Optional<ResolvedType> lombokAccessor(MethodInfo caller, MethodCallExpr call, int depth) {
        if (depth > MAX_MODELED_EXPRESSION_DEPTH) return Optional.empty();
        Optional<ResolvedType> receiver;
        if (call.getScope().isEmpty()) {
            try { receiver = Optional.of(new com.github.javaparser.resolution.model.typesystem.ReferenceTypeImpl(caller.type.resolve())); }
            catch (RuntimeException | StackOverflowError ignored) { return Optional.empty(); }
        } else receiver = expressionType(caller, call.getScope().orElseThrow(), depth + 1);
        if (receiver.isEmpty() || !receiver.get().isReferenceType()) return Optional.empty();
        ResolvedReferenceType receiverRef = receiver.get().asReferenceType();
        TypeInfo source = types.get(receiverRef.getQualifiedName());
        if (source == null || source.duplicate) return Optional.empty();
        List<ResolvedReferenceType> hierarchy = new ArrayList<>();
        hierarchy.add(receiverRef);
        try { hierarchy.addAll(receiverRef.getAllAncestors()); }
        catch (RuntimeException | StackOverflowError ignored) { return Optional.empty(); }
        for (ResolvedReferenceType at : hierarchy) {
            TypeInfo owner = types.get(at.getQualifiedName());
            if (owner == null || owner.duplicate) continue;
            // A source declaration with this name/arity prevents generation, even if its call cannot resolve.
            if (owner.methods.stream().anyMatch(m -> m.ast.getNameAsString().equals(call.getNameAsString())
                    && m.ast.getParameters().size() == call.getArguments().size())) return Optional.empty();
            for (FieldDeclaration field : owner.ast.getFields()) {
                if (field.isStatic() || (!generatedAccessor(owner.ast, field, true) && !generatedAccessor(owner.ast, field, false))) continue;
                Optional<AccessorOptions> options = accessorOptions(owner, field);
                if (options.isEmpty()) continue;
                for (VariableDeclarator variable : field.getVariables()) {
                    String fieldName = variable.getNameAsString();
                    if (fieldName.startsWith("$") || field.isStatic()) continue;
                    String cap = Character.toUpperCase(fieldName.charAt(0)) + fieldName.substring(1);
                    boolean primitiveBoolean = variable.getType().isPrimitiveType() && variable.getType().asString().equals("boolean");
                    String getter = primitiveBoolean ? (fieldName.startsWith("is") && fieldName.length() > 2 && Character.isUpperCase(fieldName.charAt(2))
                            ? fieldName : "is" + cap) : "get" + cap;
                    String setter = "set" + (primitiveBoolean && fieldName.startsWith("is") && fieldName.length() > 2 && Character.isUpperCase(fieldName.charAt(2))
                            ? fieldName.substring(2) : cap);
                    boolean get = call.getNameAsString().equals(getter) && call.getArguments().isEmpty();
                    boolean set = call.getNameAsString().equals(setter) && call.getArguments().size() == 1 && !field.isFinal();
                    if ((!get && !set) || !generatedAccessor(owner.ast, field, get)) continue;
                    try {
                        Optional<ResolvedType> fieldType = at.getFieldType(fieldName);
                        if (fieldType.isEmpty()) continue;
                        if (set) {
                            Optional<ResolvedType> arg = expressionType(caller, call.getArgument(0), depth + 1);
                            if (arg.isEmpty() || !fieldType.get().isAssignableBy(arg.get())) continue;
                            return Optional.of(options.get().chain() ? at : ResolvedVoidType.INSTANCE);
                        }
                        return fieldType;
                    } catch (RuntimeException | StackOverflowError ignored) { /* Not a proven accessor. */ }
                }
            }
        }
        return Optional.empty();
    }
    private record AccessorOptions(boolean chain) { }

    /** Lombok 1.18.24+ cascade: field, declaring type, lexical enclosing types, then configuration.
     * Java subclass annotations never reconfigure an inherited field's generated methods.
     */
    private Optional<AccessorOptions> accessorOptions(TypeInfo owner, FieldDeclaration field) {
        return accessorOptionsCache.computeIfAbsent(field, ignored -> {
            Optional<AccessorOptions> result = computeAccessorOptions(owner, field);
            if (result.isEmpty() && unsupportedAccessors.add(owner.ast))
                diagnostic("LOMBOK_CONFIG_UNSUPPORTED",
                        "Lombok accessor options are unsupported; generated names and return types are not assumed.",
                        evidence(owner.file, owner.ast));
            return result;
        });
    }
    private Optional<AccessorOptions> computeAccessorOptions(TypeInfo info, FieldDeclaration field) {
        TypeDeclaration<?> owner = info.ast;
        List<com.github.javaparser.ast.nodeTypes.NodeWithAnnotations<?>> scopes = new ArrayList<>();
        scopes.add(field);
        for (Node at = owner; at != null; at = at.getParentNode().orElse(null))
            if (at instanceof TypeDeclaration<?> type) scopes.add(type);
        Boolean chain = null, fluent = null, prefixEmpty = null;
        for (com.github.javaparser.ast.nodeTypes.NodeWithAnnotations<?> scope : scopes) {
            List<AnnotationExpr> annotations = scope.getAnnotations().stream()
                    .filter(a -> annotationMatches(a, "lombok.experimental.Accessors")).toList();
            if (annotations.size() > 1) return Optional.empty();
            if (annotations.isEmpty() || annotations.get(0) instanceof MarkerAnnotationExpr) continue;
            if (!(annotations.get(0) instanceof NormalAnnotationExpr normal)) return Optional.empty();
            Set<String> names = new HashSet<>();
            for (MemberValuePair pair : normal.getPairs()) {
                String name = pair.getNameAsString();
                if (!names.add(name)) return Optional.empty();
                if (name.equals("chain") || name.equals("fluent")) {
                    if (!(pair.getValue() instanceof BooleanLiteralExpr value)) return Optional.empty();
                    if (name.equals("chain") && chain == null) chain = value.getValue();
                    if (name.equals("fluent") && fluent == null) fluent = value.getValue();
                } else if (name.equals("prefix")) {
                    Optional<Boolean> empty = emptyPrefix(pair.getValue());
                    if (empty.isEmpty()) return Optional.empty();
                    if (prefixEmpty == null) prefixEmpty = empty.get();
                } else return Optional.empty();
            }
        }
        LombokConfiguration.Settings settings = lombokSettings.get(info.file);
        if (chain == null) {
            if (!settings.valid("lombok.accessors.chain")) return Optional.empty();
            chain = settings.booleanValue("lombok.accessors.chain").orElse(false);
        }
        if (fluent == null) {
            if (!settings.valid("lombok.accessors.fluent")) return Optional.empty();
            fluent = settings.booleanValue("lombok.accessors.fluent").orElse(false);
        }
        if (prefixEmpty == null) {
            if (!settings.valid("lombok.accessors.prefix")) return Optional.empty();
            prefixEmpty = settings.prefixes().stream().allMatch(String::isEmpty);
        }
        if (Boolean.TRUE.equals(fluent) || Boolean.FALSE.equals(prefixEmpty)) return Optional.empty();
        return Optional.of(new AccessorOptions(Boolean.TRUE.equals(chain)));
    }
    private static Optional<Boolean> emptyPrefix(Expression expression) {
        if (expression instanceof StringLiteralExpr literal) return Optional.of(literal.asString().isEmpty());
        if (!(expression instanceof ArrayInitializerExpr array)) return Optional.empty();
        boolean empty = true;
        for (Expression value : array.getValues()) {
            if (!(value instanceof StringLiteralExpr literal)) return Optional.empty();
            empty &= literal.asString().isEmpty();
        }
        return Optional.of(empty);
    }

    private static boolean generatedAccessor(TypeDeclaration<?> owner, FieldDeclaration field, boolean getter) {
        String annotation = getter ? "lombok.Getter" : "lombok.Setter";
        Optional<AnnotationExpr> local = annotation(field, annotation);
        if (local.isPresent()) return publicDefaultAccess(local.get());
        Optional<AnnotationExpr> global = annotation(owner, annotation);
        if (global.isPresent()) return publicDefaultAccess(global.get());
        return hasAnnotation(owner, "lombok.Data");
    }
    private static boolean publicDefaultAccess(AnnotationExpr annotation) {
        if (annotation instanceof MarkerAnnotationExpr) return true;
        if (annotation instanceof SingleMemberAnnotationExpr single) return publicAccessValue(single.getMemberValue());
        if (annotation instanceof NormalAnnotationExpr normal) {
            for (MemberValuePair pair : normal.getPairs()) if (pair.getNameAsString().equals("value"))
                return publicAccessValue(pair.getValue());
            return normal.getPairs().isEmpty();
        }
        return false;
    }

    private static boolean publicAccessValue(Expression value) {
        try {
            ResolvedValueDeclaration declaration;
            if (value instanceof FieldAccessExpr field) declaration = field.resolve();
            else if (value instanceof NameExpr name) declaration = name.resolve();
            else return false;
            return declaration.isEnumConstant() && declaration.getName().equals("PUBLIC")
                    && declaration.getType().isReferenceType()
                    && declaration.getType().asReferenceType().getQualifiedName().equals("lombok.AccessLevel");
        } catch (RuntimeException | StackOverflowError ignored) {
            CompilationUnit cu = value.findCompilationUnit().orElse(null);
            if (cu == null) return false;
            if (value instanceof FieldAccessExpr field && field.getNameAsString().equals("PUBLIC")) {
                if (field.getScope().toString().equals("lombok.AccessLevel")) return true;
                return field.getScope().toString().equals("AccessLevel") && cu.getImports().stream()
                        .anyMatch(i -> !i.isStatic() && !i.isAsterisk() && i.getNameAsString().equals("lombok.AccessLevel"));
            }
            return value instanceof NameExpr name && name.getNameAsString().equals("PUBLIC") && cu.getImports().stream()
                    .anyMatch(i -> i.isStatic() && i.getNameAsString().equals("lombok.AccessLevel" + (i.isAsterisk() ? "" : ".PUBLIC")));
        }
    }

    private boolean isMapperBase(String name) {
        if (name.startsWith("com.baomidou.mybatisplus.")) return true;
        TypeInfo source = types.get(name);
        if (source == null || source.duplicate || !(source.ast instanceof ClassOrInterfaceDeclaration declaration)
                || !declaration.isInterface() || declaration.getTypeParameters().isEmpty()) return false;
        return sourceExtendsMapper(source, new HashSet<>());
    }
    private Optional<MapperInfo> mapper(TypeInfo type) {
        return mapperCache.computeIfAbsent(type.name, ignored -> resolveMapper(type));
    }
    private Optional<MapperInfo> resolveMapper(TypeInfo type) {
        if (!type.isInterface()) return Optional.empty();
        boolean looksLikeMapper = false;
        try {
            ResolvedReferenceTypeDeclaration declaration = type.resolve();
            List<ResolvedReferenceType> ancestors = declaration.getAllAncestors();
            List<ResolvedReferenceType> bases = ancestors.stream()
                    .filter(t -> t.getQualifiedName().equals(BASE_MAPPER)).toList();
            looksLikeMapper = !bases.isEmpty();
            if (!looksLikeMapper) return Optional.empty();
            SortedSet<String> entities = new TreeSet<>();
            for (ResolvedReferenceType base : bases) {
                List<ResolvedType> params = base.typeParametersValues();
                if (params.size() == 1 && params.get(0).isReferenceType()) entities.add(params.get(0).asReferenceType().getQualifiedName());
            }
            if (entities.size() != 1) {
                mapperDiagnostic(type, "MAPPER_ENTITY_UNRESOLVED", "Mapper entity type could not be resolved.", evidence(type.file, type.ast));
                return Optional.empty();
            }
            TypeInfo entity = types.get(entities.first());
            if (entity == null || entity.duplicate) {
                mapperDiagnostic(type, "MAPPER_ENTITY_UNRESOLVED", "Mapper entity type could not be resolved.", evidence(type.file, type.ast));
                return Optional.empty();
            }
            Optional<AnnotationExpr> table = annotation(entity.ast, TABLE_NAME);
            Expression value = table.map(a -> {
                if (a instanceof SingleMemberAnnotationExpr single) return single.getMemberValue();
                if (a instanceof NormalAnnotationExpr normal) return normal.getPairs().stream().filter(p -> p.getNameAsString().equals("value"))
                        .map(MemberValuePair::getValue).findFirst().orElse(null);
                return null;
            }).orElse(null);
            if (!(value instanceof StringLiteralExpr literal) || literal.asString().isBlank()) {
                mapperDiagnostic(type, "TABLE_NAME_UNRESOLVED", "Entity table name is not a string literal.", evidence(entity.file, entity.ast));
                return Optional.empty();
            }
            return Optional.of(new MapperInfo(literal.asString(), evidence(entity.file, table.orElseThrow())));
        } catch (RuntimeException | StackOverflowError failure) {
            // Do not infer a table (or even mapper identity) merely from an identifier's spelling.
            if (looksLikeMapper || directlyNamesMapper(type)) mapperDiagnostic(type, "MAPPER_ENTITY_UNRESOLVED",
                    "Mapper entity type could not be resolved.", evidence(type.file, type.ast));
            return Optional.empty();
        }
    }
    private boolean directlyNamesMapper(TypeInfo type) {
        return sourceExtendsMapper(type, new HashSet<>());
    }
    private void mapperDiagnostic(TypeInfo mapper, String code, String message, Map<String, Object> evidence) {
        if (mapperDiagnosed.add(mapper.name + "\u0000" + code)) diagnostic(code, message, evidence);
    }
    private boolean sql(MethodInfo method) {
        if (!method.type.isInterface()) return false;
        List<AnnotationExpr> annotations = method.ast.getAnnotations().stream()
                .filter(a -> SQL_ANNOTATIONS.stream().anyMatch(s -> annotationMatches(a, "org.apache.ibatis.annotations." + s))).toList();
        if (annotations.isEmpty()) return false;
        Optional<MapperInfo> mapper = mapper(method.type);
        for (AnnotationExpr annotation : annotations) {
            diagnostic("SQL_NOT_ANALYZED", "Mapper SQL annotation was not analyzed.", evidence(method.file, annotation));
            mapper.ifPresent(m -> access(method, m, "unknown", "unresolved", evidence(method.file, annotation)));
        }
        return true;
    }
    private void access(MethodInfo caller, MapperInfo mapper, String operation, String certainty, Map<String, Object> evidence) {
        String id = "table:" + mapper.table();
        Map<String, Object> table = object("id", id, "kind", "table", "name", mapper.table(), "evidence", mapper.evidence());
        Map<String, Object> old = nodes.get(id);
        if (old == null || evidenceKey(mapper.evidence()).compareTo(evidenceKey(map(old.get("evidence")))) < 0) nodes.put(id, table);
        edge(caller.id(), id, "accesses", certainty, evidence, operation);
    }
    /** Declaration inventory does not invent an access edge for an otherwise unused entity. */
    private void inventoryTable(TypeInfo type) {
        Optional<AnnotationExpr> table = annotation(type.ast, TABLE_NAME);
        if (table.isEmpty()) return;
        AnnotationExpr declared = table.orElseThrow();
        Expression value = declared instanceof SingleMemberAnnotationExpr single ? single.getMemberValue() : null;
        if (declared instanceof NormalAnnotationExpr normal) value = normal.getPairs().stream()
                .filter(pair -> pair.getNameAsString().equals("value"))
                .map(MemberValuePair::getValue).findFirst().orElse(null);
        if (!(value instanceof StringLiteralExpr literal) || literal.asString().isBlank()) {
            diagnostic("TABLE_NAME_UNRESOLVED", "Entity table name is not a string literal.", evidence(type.file, declared));
            return;
        }
        String id = "table:" + literal.asString();
        Map<String, Object> location = evidence(type.file, declared);
        Map<String, Object> previous = nodes.get(id);
        if (previous == null || evidenceKey(location).compareTo(evidenceKey(map(previous.get("evidence")))) < 0)
            nodes.put(id, object("id", id, "kind", "table", "name", literal.asString(), "evidence", location));
    }
    private static String operation(String name) {
        if (name.startsWith("select") || name.startsWith("exists") || name.startsWith("count")) return "read";
        if (name.startsWith("insert") || name.startsWith("update") || name.startsWith("delete")) return "write";
        return "unknown";
    }
    private record MapperInfo(String table, Map<String, Object> evidence) { }

    /** Reconstruct only proven access sites after freezing all historical traversal results.
     * Even retaining lazy resolver objects during traversal can change JavaParser cache behavior.
     */
    private List<DataOperationAdapter.Access> dataAccesses(Map<String, Object> document) {
        List<DataOperationAdapter.Access> result = new ArrayList<>();
        Map<String, MethodInfo> methods = new HashMap<>();
        for (TypeInfo type : types.values()) for (MethodInfo method : type.methods) if (method.id != null) methods.put(method.id, method);
        Set<Object> overloadIndependentSites = overloadIndependentEvidence(maps(document.get("diagnostics")));
        for (Map<String, Object> relation : maps(document.get("edges"))) if ("accesses".equals(relation.get("kind"))) {
            MethodInfo caller = methods.get(relation.get("from"));
            if (caller == null) continue;
            Set<Map<String, Object>> points = new HashSet<>(); points.add(map(relation.get("evidence")));
            if (relation.get("evidences") != null) points.addAll(maps(relation.get("evidences")));
            for (MethodCallExpr call : calls(caller)) {
                Map<String, Object> at = evidence(caller.file, call);
                if (!points.contains(at)) continue;
                Optional<ResolvedType> receiver = receiverType(caller, call);
                if (receiver.isEmpty() || !receiver.get().isReferenceType()) continue;
                String owner = receiver.get().asReferenceType().getQualifiedName();
                TypeInfo source = types.get(owner);
                if (source == null) continue;
                Optional<MapperInfo> mapper = mapper(source);
                if (mapper.isEmpty() || !("table:" + mapper.get().table()).equals(relation.get("to"))) continue;
                boolean unresolved = overloadIndependentSites.contains(at);
                ResolvedMethodDeclaration declaration = null;
                if (!unresolved) try {
                    try { declaration = call.resolve(); }
                    catch (RuntimeException | StackOverflowError failure) {
                        declaration = resolveWithAccessorTypes(caller, call, 0).map(MethodUsage::getDeclaration).orElse(null);
                    }
                } catch (RuntimeException | StackOverflowError ignored) { }
                List<String> candidates = unresolved && relation.get("candidates") instanceof List<?> values
                        ? values.stream().map(String.class::cast).toList() : List.of();
                result.add(new DataOperationAdapter.Access(caller.id, owner, mapperEntity(source), (String) relation.get("to"),
                        operation(call.getNameAsString()), caller.file, caller.ast, call, declaration, candidates));
            }
        }
        return result;
    }
    private void clearMapperEntityNames() {
        mapperEntityNames.clear();
        mapperEntityNameCharacters = 0;
    }
    private void reportMapperMetrics() {
        ProgressEvents.mapperMetrics(mapperEntityAttempts, mapperEntityCacheHits, mapperEntityFailures);
    }
    private String mapperEntity(TypeInfo type) {
        if (type == null) return "";
        String cached = mapperEntityNames.get(type);
        if (cached != null) {
            mapperEntityCacheHits++;
            if ((mapperEntityAttempts + mapperEntityCacheHits) % 128 == 0) reportMapperMetrics();
            return cached;
        }
        mapperEntityAttempts++;
        try {
            SortedSet<String> names = new TreeSet<>();
            for (ResolvedReferenceType base : type.resolve().getAllAncestors()) if (base.getQualifiedName().equals(BASE_MAPPER))
                for (ResolvedType parameter : base.typeParametersValues()) if (parameter.isReferenceType()) names.add(parameter.asReferenceType().getQualifiedName());
            // Publish only after the entire original traversal, including generic reads, succeeds.
            String result = names.size() == 1 ? names.first() : "";
            if (mapperEntityNames.size() < MAX_MAPPER_ENTITY_CACHE_ENTRIES
                    && result.length() <= MAX_MAPPER_ENTITY_CACHE_CHARACTERS - mapperEntityNameCharacters) {
                mapperEntityNames.put(type, result);
                mapperEntityNameCharacters += result.length();
            }
            return result;
        } catch (RuntimeException | StackOverflowError ignored) {
            mapperEntityFailures++;
            return "";
        } finally {
            reportMapperMetrics();
        }
    }

    private void serviceOperations(Map<String,Object> document,List<String> roots) {
        Set<String> emitted = new HashSet<>();
        for (var node : maps(document.get("nodes"))) emitted.add((String)node.get("id"));
        Map<String,DataOperationAdapter.Source> sources = new TreeMap<>();
        List<MyBatisServiceOperations.Site> sites = new ArrayList<>();
        for (TypeInfo type : types.values()) if (!type.testSource && !type.duplicate && type.anonymous == null) {
            sources.put(type.name,new DataOperationAdapter.Source(type.name,type.file,type.ast));
            for (MethodInfo method : type.methods) if (method.id != null && emitted.contains(method.id))
                for (MethodCallExpr call : calls(method)) {
                    Optional<ResolvedType> receiver = receiverType(method,call);
                    if (receiver.isEmpty() || !receiver.get().isReferenceType()) continue;
                    ResolvedMethodDeclaration declaration;
                    try { declaration=validatedCallDeclaration(method,call); }
                    catch (RuntimeException | StackOverflowError failure) {
                        declaration=resolveWithAccessorTypes(method,call,0).map(MethodUsage::getDeclaration).orElse(null);
                    }
                    if (declaration != null) sites.add(new MyBatisServiceOperations.Site(method.id,method.file,method.ast,call,receiver.get().asReferenceType(),declaration));
                }
        }
        MyBatisServiceOperations.enrich(document,new DataOperationAdapter.Context(root,roots,sources),sites);
    }

    /** Last adaptation: never changes the historical solver traversal or metrics. */
    private void dataOperations(Map<String, Object> document, List<String> roots) {
        DataOperationAdapter adapter = new MyBatisDataOperationAdapter();
        Map<String, DataOperationAdapter.Source> sources = new TreeMap<>();
        for (TypeInfo type : types.values()) if (!type.testSource && !type.duplicate && type.anonymous == null)
            sources.put(type.name, new DataOperationAdapter.Source(type.name, type.file, type.ast));
        var context = new DataOperationAdapter.Context(root, roots, sources);
        SortedMap<String, Map<String, Object>> outputNodes = new TreeMap<>();
        for (Map<String, Object> node : maps(document.get("nodes"))) outputNodes.put((String) node.get("id"), node);
        SortedMap<String, Edge> outputEdges = new TreeMap<>();
        // Reuse original serialized maps, including mocked=true/false exercises variants.
        Map<String, Map<String, Object>> originalEdges = new TreeMap<>();
        for (Map<String, Object> value : maps(document.get("edges"))) originalEdges.put(edgeKey(value), value);
        Map<Object, List<String>> accessesByFrom = originalAccessesByFrom(originalEdges);
        Set<String> removed = new HashSet<>();
        Map<String, List<Map<String, Object>>> declaredFacts = new TreeMap<>();
        for (DataOperationAdapter.Access access : dataAccesses(document)) {
            boolean declared = mapperCache.entrySet().stream().anyMatch(entry -> entry.getValue().isPresent()
                    && access.caller().startsWith("java:" + entry.getKey() + "#"));
            var operation = adapter.operation(context, access, declared).orElseThrow();
            if (declared) {
                declaredFacts.computeIfAbsent(operation.id(), ignored -> new ArrayList<>()).add(operation.fact());
                continue;
            }
            Map<String, Object> prior = outputNodes.get(operation.id());
            if (prior == null || evidenceKey(map(operation.node().get("evidence"))).compareTo(evidenceKey(map(prior.get("evidence")))) < 0)
                outputNodes.put(operation.id(), operation.node());
            removed.add(access.caller() + "\u0000" + access.table() + "\u0000accesses");
            Map<String, Object> at = MyBatisDataOperationAdapter.evidence(access.file(), access.call());
            dataEdge(outputEdges, access.caller(), operation.id(), "calls", "certain", at, null, List.of());
            dataEdge(outputEdges, operation.id(), access.table(), "accesses", "certain", at, access.operation(), access.candidates());
        }
        for (var entry : declaredFacts.entrySet()) {
            Map<String, Object> node = outputNodes.get(entry.getKey());
            if (node == null) continue;
            Map<String, Object> fact = entry.getValue().get(0);
            if (entry.getValue().size() > 1) {
                fact = new LinkedHashMap<>(fact);
                fact.put("conditions", List.of()); fact.put("conditionsComplete", false);
                fact.remove("set"); fact.remove("orderBy"); fact.remove("limit");
                fact.put("unresolved", List.of("Multiple data-operation statements; conditions cannot be flattened"));
                if (entry.getValue().stream().map(f -> f.get("verb")).distinct().count() > 1) fact.put("verb", "unknown");
                if (entry.getValue().stream().map(f -> f.get("operation")).distinct().count() > 1) fact.put("operation", "unknown");
            }
            node.put("dataOperation", fact);
        }
        List<Map<String, Object>> outputDiagnostics = new ArrayList<>(maps(document.get("diagnostics")));
        Set<Object> analyzedSqlEvidence = new HashSet<>();
        for (TypeInfo type : types.values()) if (sources.containsKey(type.name) && type.isInterface())
            for (MethodInfo method : type.methods) if (method.id != null && outputNodes.containsKey(method.id)) {
                var parsed = adapter.declaredSql(context, sources.get(type.name), method.ast);
                if (parsed.isEmpty()) continue;
                Map<String, Object> fact = parsed.get();
                mapperCache.getOrDefault(type.name, Optional.empty()).ifPresent(mapper -> fact.put("entity", mapperEntity(type)));
                outputNodes.get(method.id).put("dataOperation", fact);
                String table = (String) fact.get("table");
                outputNodes.putIfAbsent(table, object("id", table, "kind", "table", "name", table.substring(6), "evidence", fact.get("evidence")));
                removed.addAll(accessesByFrom.getOrDefault(method.id, List.of()));
                dataEdge(outputEdges, method.id, table, "accesses", "certain", map(fact.get("evidence")), (String) fact.get("operation"), List.of());
                Object sqlAt = map(fact.get("sqlSource")).get("evidence");
                collectAnalyzedSqlEvidence(outputDiagnostics, analyzedSqlEvidence, sqlAt);
            }
        removeAnalyzedSqlDiagnostics(outputDiagnostics, analyzedSqlEvidence);
        // An emitted mapper symbol can have no historical outgoing access (for example an
        // unresolved wrapper overload). Enrich that symbol only: never extend the old graph boundary.
        for (TypeInfo type : types.values()) if (sources.containsKey(type.name) && type.isInterface()) {
            Optional<MapperInfo> mapper = mapper(type);
            if (mapper.isEmpty()) continue;
            for (MethodInfo method : type.methods) if (method.id != null && outputNodes.containsKey(method.id)
                    && !outputNodes.get(method.id).containsKey("dataOperation")) {
                // Leave annotation/provider failures to the original access-based fallback below.
                boolean oldAccess = accessesByFrom.containsKey(method.id);
                if (oldAccess) continue;
                adapter.declaration(context, sources.get(type.name), method.ast, mapperEntity(type), "table:" + mapper.get().table())
                        .ifPresent(fact -> outputNodes.get(method.id).put("dataOperation", fact));
            }
        }
        // SQL providers/non-literal statements retain their old diagnostic and access. They
        // still get an explicit unknown fact so every accesses endpoint is a data operation.
        for (Map<String, Object> relation : originalEdges.values()) if ("accesses".equals(relation.get("kind"))) {
            String id = (String) relation.get("from");
            Map<String, Object> node = outputNodes.get(id);
            String key = id + "\u0000" + relation.get("to") + "\u0000accesses";
            if (removed.contains(key) || node == null || node.containsKey("dataOperation")) continue;
            String entity = mapperCache.getOrDefault((String) node.get("className"), Optional.empty()).map(ignored -> mapperEntity(types.get((String) node.get("className")))).orElse("");
            node.put("dataOperation", object("verb", "unknown", "operation", relation.get("operation"), "table", relation.get("to"),
                    "entity", entity, "conditions", List.of(), "conditionsComplete", false, "style", "annotation-sql",
                    "evidence", relation.get("evidence"), "unresolved", List.of("Mapper statement cannot be statically analyzed")));
        }
        List<Map<String, Object>> relations = mergeDataEdges(originalEdges, outputEdges, removed);
        document.put("nodes", new ArrayList<>(outputNodes.values()));
        document.put("edges", relations);
        document.put("diagnostics", outputDiagnostics);
    }
    private static Set<Object> overloadIndependentEvidence(List<Map<String, Object>> diagnostics) {
        Set<Object> sites = new HashSet<>();
        for (Map<String, Object> diagnostic : diagnostics) if ("CALL_UNRESOLVED".equals(diagnostic.get("code"))
                && String.valueOf(diagnostic.get("message")).contains("overload_independent")) sites.add(diagnostic.get("evidence"));
        return sites;
    }

    private static Map<Object, List<String>> originalAccessesByFrom(Map<String, Map<String, Object>> originalEdges) {
        Map<Object, List<String>> byFrom = new HashMap<>();
        for (var entry : originalEdges.entrySet()) if ("accesses".equals(entry.getValue().get("kind")))
            byFrom.computeIfAbsent(entry.getValue().get("from"), ignored -> new ArrayList<>()).add(entry.getKey());
        return byFrom;
    }

    private static void collectAnalyzedSqlEvidence(List<Map<String, Object>> diagnostics, Set<Object> sites, Object sqlAt) {
        if (sqlAt != null) {
            sites.add(sqlAt);
            return;
        }
        // Normal declaredSql facts have non-null evidence. Preserve the old exceptional/null
        // behavior at this exact point instead of making null a matching evidence value.
        removeAnalyzedSqlDiagnostics(diagnostics, sites);
        sites.clear();
        diagnostics.removeIf(d -> "SQL_NOT_ANALYZED".equals(d.get("code")) && sqlAt.equals(d.get("evidence")));
    }

    private static void removeAnalyzedSqlDiagnostics(List<Map<String, Object>> diagnostics, Set<Object> sites) {
        if (!sites.isEmpty()) diagnostics.removeIf(d -> "SQL_NOT_ANALYZED".equals(d.get("code")) && sites.contains(d.get("evidence")));
    }

    private static List<Map<String, Object>> mergeDataEdges(Map<String, Map<String, Object>> originalEdges,
                                                           Map<String, Edge> outputEdges, Set<String> removed) {
        Set<String> replacements = new HashSet<>();
        for (var entry : outputEdges.entrySet()) if (!entry.getValue().evidences.isEmpty()) replacements.add(entry.getKey());
        List<Map<String, Object>> relations = new ArrayList<>();
        for (var entry : originalEdges.entrySet()) {
            if (removed.contains(entry.getKey())) continue;
            Map<String, Object> value = entry.getValue();
            String baseKey = value.get("from") + "\u0000" + value.get("to") + "\u0000" + value.get("kind");
            if (!replacements.contains(baseKey)) relations.add(value);
        }
        // dataEdge keys use the Edge's final from/to/kind fields; json emits those unchanged.
        // Thus later output entries cannot remove an earlier new edge, and may be appended once.
        for (var entry : outputEdges.entrySet()) if (!entry.getValue().evidences.isEmpty()) relations.add(entry.getValue().json());
        relations.sort(Comparator.comparing(CallChainAnalyzer::edgeKey));
        return relations;
    }

    private static void dataEdge(Map<String, Edge> output, String from, String to, String kind, String certainty,
                                 Map<String, Object> at, String operation, List<String> candidates) {
        String key = from + "\u0000" + to + "\u0000" + kind;
        Edge edge = output.computeIfAbsent(key, ignored -> new Edge(from, to, kind, "derived", certainty));
        edge.add(certainty, at, operation); edge.candidates.addAll(candidates);
    }

    /** Retain historical diagnostics; filled means an independently proven graph path exists. */
    private void unresolvedCalls(Map<String, Object> document) {
        SortedMap<String, Map<String, Object>> output = new TreeMap<>();
        for (Map<String, Object> node : maps(document.get("nodes"))) output.put((String) node.get("id"), node);
        List<Map<String, Object>> relations = new ArrayList<>(maps(document.get("edges")));
        Map<Object, List<Map<String, Object>>> relationsByFrom = relationsByFrom(relations);
        List<MethodInfo> methods = types.values().stream().filter(t -> !t.duplicate)
                .flatMap(t -> t.methods.stream()).toList();
        Map<String, List<MethodInfo>> methodsByFile = methodsByFile(methods);
        Map<MethodInfo, String> owners = new IdentityHashMap<>();
        // Preserve the historical last-match-wins order, without M x N evidence
        // map allocations/comparisons. Reuse existing immutable evidence values.
        Map<Object, String> ownerByEvidence = new HashMap<>();
        for (Map<String, Object> node : output.values())
            if ("symbol".equals(node.get("kind")) || "test".equals(node.get("kind")))
                ownerByEvidence.put(node.get("evidence"), (String) node.get("id"));
        for (MethodInfo method : methods) {
            String owner = ownerByEvidence.get(method.evidence());
            if (owner != null) owners.put(method, owner);
        }

        // A framework declaration is shared by many entities. Bind the receiver at each call
        // site instead of incorrectly giving generic BaseMapperX<T> a single global table.
        DataOperationAdapter adapter = new MyBatisDataOperationAdapter();
        Map<String, DataOperationAdapter.Source> sources = new TreeMap<>();
        for (TypeInfo type : types.values()) if (!type.duplicate && !type.testSource && type.anonymous == null)
            sources.put(type.name, new DataOperationAdapter.Source(type.name, type.file, type.ast));
        var context = new DataOperationAdapter.Context(root, List.of(), sources);
        for (MethodInfo method : methods) if (!method.type.testSource && owners.containsKey(method))
            for (MethodCallExpr call : calls(method)) {
                Optional<ResolvedType> receiver = receiverType(method, call);
                if (receiver.isEmpty() || !receiver.get().isReferenceType()) continue;
                TypeInfo type = types.get(receiver.get().asReferenceType().getQualifiedName());
                if (type == null) continue;
                Optional<MapperInfo> mapper = siteMapper(type);
                if (mapper.isEmpty()) continue;
                ResolvedMethodDeclaration declaration = null;
                try { declaration = call.resolve(); } catch (RuntimeException | StackOverflowError ignored) { }
                List<String> candidates = List.of();
                if (declaration != null) {
                    if (!siteFrameworkOwner(declaration.declaringType().getQualifiedName())) continue;
                } else {
                    var proof = overloadIndependentMapperAccess.resolve(receiver.get().asReferenceType(), call.getNameAsString(), call.getArguments().size());
                    if (proof.isEmpty()) continue;
                    candidates = proof.get().candidateMethods();
                }
                Map<String, Object> at = evidence(method.file, call);
                String from = owners.get(method), table = "table:" + mapper.get().table();
                // Already modeled access at this exact invocation: retain it byte-for-byte.
                if (relationsByFrom.getOrDefault(from, List.of()).stream().anyMatch(e -> from.equals(e.get("from"))
                        && (("accesses".equals(e.get("kind")) && table.equals(e.get("to")))
                        || ("calls".equals(e.get("kind")) && String.valueOf(e.get("to")).startsWith("dataop:")))
                        && edgeAt(e, at))) continue;
                String operation = operation(call.getNameAsString());
                if (operation.equals("unknown")) continue;
                var access = new DataOperationAdapter.Access(from, type.name, siteEntity(type), table,
                        operation, method.file, method.ast, call, declaration, candidates);
                var data = adapter.operation(context, access, false).orElseThrow();
                output.putIfAbsent(data.id(), data.node());
                output.putIfAbsent(table, object("id", table, "kind", "table", "name", mapper.get().table(), "evidence", mapper.get().evidence()));
                appendRelation(relations, relationsByFrom, from, data.id(), "calls", at, null, List.of());
                appendRelation(relations, relationsByFrom, data.id(), table, "accesses", at, operation, candidates);
            }

        for (Map<String, Object> diagnostic : maps(document.get("diagnostics"))) {
            if (!"CALL_UNRESOLVED".equals(diagnostic.get("code"))) continue;
            Map<String, Object> at = map(diagnostic.get("evidence"));
            List<MethodInfo> containing = containingMethods(methodsByFile, at);
            if (containing.isEmpty()) throw new IllegalStateException("CALL_UNRESOLVED has no source method: " + at);
            MethodInfo method = containing.get(0);
            String owner = owners.get(method);
            if (owner == null) {
                owner = method.id(); owners.put(method, owner);
                Map<String, Object> declaration = method.json();
                if (method.type.testSource) { declaration.put("diagnosticOnly", true); declaration.put("sourceSet", "test"); }
                output.putIfAbsent(owner, declaration);
            }
            final String sourceMethod = owner;
            MethodCallExpr call = calls(method).stream().filter(c -> evidence(method.file, c).equals(at)
                    && (raw(c).equals(diagnostic.get("expression")) || containsConfigurationPayload(c)))
                    .findFirst().orElse(null);
            MethodInfo target = call == null ? null : generatedTarget(method, call);
            boolean framework = call != null && frameworkCall(method, call);
            boolean wrapper = call != null && callbackCovered(method, sourceMethod, call, relationsByFrom.getOrDefault(sourceMethod, List.of()));
            boolean library = call != null && libraryCall(method, call);
            String category = UnresolvedCallClassification.category(target != null, framework, wrapper, library);
            if (target != null && !method.type.testSource) {
                output.putIfAbsent(target.id(), target.json());
                appendRelation(relations, relationsByFrom, sourceMethod, target.id(), "calls", at, null, List.of());
            }
            final String generatedId = target == null ? "" : target.id();
            final String frameworkName = call == null ? "" : "#" + call.getNameAsString() + "(";
            List<String> proofs = relationsByFrom.getOrDefault(sourceMethod, List.of()).stream().filter(e -> sourceMethod.equals(e.get("from")) && edgeAt(e, at)
                    && ((target != null && generatedId.equals(e.get("to"))) || (framework &&
                        ((String.valueOf(e.get("to")).startsWith("dataop:") && String.valueOf(e.get("to")).contains(frameworkName))
                        || "accesses".equals(e.get("kind"))))))
                    .map(CallChainAnalyzer::relationId).sorted().toList();
            boolean filled = (category.equals("generated") || category.equals("framework")) && !proofs.isEmpty();
            diagnostic.put("category", category); diagnostic.put("sourceMethod", sourceMethod); diagnostic.put("filled", filled);
            Map<String, Object> item = object("expression", diagnostic.get("expression"), "evidence", at,
                    "reason", diagnostic.get("reason"), "category", category, "filled", filled);
            if (filled) { diagnostic.put("edgeIds", proofs); item.put("edgeIds", proofs); }
            @SuppressWarnings("unchecked") List<Map<String, Object>> unresolved = (List<Map<String, Object>>) output.get(sourceMethod)
                    .computeIfAbsent("unresolvedCalls", ignored -> new ArrayList<Map<String, Object>>());
            unresolved.add(item);
        }
        document.put("nodes", new ArrayList<>(output.values()));
        relations.sort(Comparator.comparing(CallChainAnalyzer::edgeKey)); document.put("edges", relations);
    }

    private static Map<String, List<MethodInfo>> methodsByFile(List<MethodInfo> methods) {
        Map<String, List<MethodInfo>> byFile = new HashMap<>();
        for (MethodInfo method : methods) byFile.computeIfAbsent(method.file, ignored -> new ArrayList<>()).add(method);
        return byFile;
    }

    private static List<MethodInfo> containingMethods(Map<String, List<MethodInfo>> byFile, Map<String, Object> at) {
        return byFile.getOrDefault(at.get("file"), List.of()).stream().filter(m -> contains(m.evidence(), at))
                .sorted(Comparator.comparingInt(m -> m.ast.getEnd().orElseThrow().line - m.ast.getBegin().orElseThrow().line)).toList();
    }

    private static Map<String, MethodInfo> firstMethodsById(Collection<TypeInfo> types) {
        Map<String, MethodInfo> first = new HashMap<>();
        for (TypeInfo type : types) for (MethodInfo method : type.methods)
            if (method.id != null) first.putIfAbsent(method.id, method);
        return first;
    }

    // T48 is proof-only, after the frozen T47 pass. Never reuse its type cache for new inference.
    private final List<Map<String, Object>> classificationProofs = new ArrayList<>();
    private LombokBuilderModel noiseBuilderModel;
    private final Map<Expression, Optional<ResolvedType>> noiseTypes = new IdentityHashMap<>();
    private final Set<Expression> noisePending = Collections.newSetFromMap(new IdentityHashMap<>());
    private static final Set<String> WRAPPERS = Set.of(
            "com.baomidou.mybatisplus.core.conditions.query.LambdaQueryWrapper",
            "com.baomidou.mybatisplus.core.conditions.update.LambdaUpdateWrapper",
            "com.baomidou.mybatisplus.core.conditions.query.QueryWrapper",
            "com.baomidou.mybatisplus.core.conditions.update.UpdateWrapper");
    private static final Set<String> CONDITION_METHODS = Set.of("eq", "ne", "gt", "ge", "lt", "le", "like", "notLike",
            "likeLeft", "likeRight", "between", "notBetween", "in", "notIn", "inSql", "notInSql", "isNull", "isNotNull",
            "and", "or", "nested", "not", "orderByAsc", "orderByDesc", "groupBy", "having", "last", "apply", "exists", "notExists", "set", "setSql");

    private void classifyNoise(Map<String, Object> document) {
        noiseBuilderModel = new LombokBuilderModel(solver);
        for (TypeInfo type : types.values()) if (type.anonymous == null)
            noiseBuilderModel.register(type.ast, lombokSettings.get(type.file), type.duplicate);
        Map<String, Map<String, Object>> output = new HashMap<>();
        maps(document.get("nodes")).forEach(n -> output.put(String.valueOf(n.get("id")), n));
        Map<String, MethodInfo> firstMethodsById = firstMethodsById(types.values());
        for (Map<String, Object> diagnostic : maps(document.get("diagnostics"))) {
            if (!"CALL_UNRESOLVED".equals(diagnostic.get("code")) || !"unknown".equals(diagnostic.get("category"))) continue;
            String id = String.valueOf(diagnostic.get("sourceMethod"));
            MethodInfo method = firstMethodsById.get(id);
            if (method == null) continue;
            Map<String, Object> at = map(diagnostic.get("evidence"));
            MethodCallExpr call = calls(method).stream().filter(c -> evidence(method.file, c).equals(at)
                    && raw(c).equals(diagnostic.get("expression"))).findFirst().orElse(null);
            Map<String, Object> proof = call == null ? null : noiseProof(method, call);
            String category = proof == null ? "unknown" : String.valueOf(proof.get("category"));
            Map<String, Object> row = object("sourceMethod", id, "expression", diagnostic.get("expression"), "evidence", at,
                    "oldCategory", "unknown", "newCategory", category);
            if (call != null) {
                row.put("receiverExpression", call.getScope().map(Node::toString).orElse("this"));
                row.put("resolvedReceiverType", noiseReceiver(method, call, 0).map(ResolvedType::describe).orElse(null));
                row.put("receiverBinding", receiverBinding(method, call));
            }
            if (proof != null) row.put("typeEvidence", proof);
            else row.put("limitation", "No unique source receiver plus supported field/accessor or Wrapper inheritance/member proof; not classified by spelling. Original failure: " + diagnostic.get("reason"));
            classificationProofs.add(row);
            if (proof == null) continue;
            diagnostic.put("category", category);
            for (Map<String, Object> item : maps(output.get(id).get("unresolvedCalls")))
                if (at.equals(item.get("evidence")) && diagnostic.get("expression").equals(item.get("expression"))) item.put("category", category);
        }
    }
    private Map<String, Object> noiseProof(MethodInfo caller, MethodCallExpr call) {
        var builder = noiseBuilderModel.proof(call, caller.type.ast, e -> noiseType(caller, e, 0));
        if (builder.isPresent()) {
            var proof = builder.get(); TypeInfo owner = types.get(proof.owner());
            if (owner != null && !owner.duplicate) return object("category", "accessor", "receiverType", proof.owner() + "#validated-Lombok-builder",
                    "declaringType", proof.owner(), "declarationEvidence", evidence(owner.file, proof.declaration()),
                    "fieldEvidence", proof.fields().stream().map(n -> evidence(owner.file, n)).toList(),
                    "member", call.getNameAsString(), "mechanism", "Existing validated Lombok Builder state machine: exact source annotation/slots/configuration, argument assignability, no generated node/edge.");
        }
        Optional<ResolvedType> receiver = noiseReceiver(caller, call, 0);
        if (receiver.isEmpty() || !receiver.get().isReferenceType()) return null;
        ResolvedReferenceType reference = receiver.get().asReferenceType();
        if (conditionMember(reference, call)) return object("category", "query_condition", "receiverType", reference.describe(),
                "receiverExpression", call.getScope().map(Node::toString).orElse("this"), "inheritance", wrapperLineage(reference),
                "inheritanceEvidence", wrapperInheritanceEvidence(reference), "resolvedMembers", conditionDeclarations(reference, call),
                "member", call.getNameAsString(), "mechanism", "Exact resolved MyBatis-Plus Wrapper ancestry and fluent member; source overrides rejected.");
        return accessorProof(caller, call, reference, 0).map(AccessorProof::evidence).orElse(null);
    }
    private Map<String, Object> receiverBinding(MethodInfo caller, MethodCallExpr call) {
        Expression scope = call.getScope().orElse(null);
        if (scope instanceof NameExpr name) {
            Parameter parameter = lambdaParameter(name);
            if (parameter != null) {
                LambdaExpr lambda = (LambdaExpr)parameter.getParentNode().orElseThrow();
                Node parent = lambda.getParentNode().orElse(lambda);
                List<Map<String, Object>> declarations = new ArrayList<>();
                if (parent instanceof MethodCallExpr outer) {
                    TypeInfo owner = outer.getScope().orElse(null) instanceof NameExpr type ? types.get(sourceTypeName(caller.type, type.getNameAsString())) : null;
                    if (owner == null && outer.getScope().isEmpty()) owner = caller.type;
                    if (owner != null) for (MethodInfo method : owner.methods) if (method.ast.getNameAsString().equals(outer.getNameAsString())
                            && method.ast.getParameters().size() == outer.getArguments().size())
                        declarations.add(object("owner", owner.name, "signature", method.ast.getDeclarationAsString(), "evidence", method.evidence()));
                }
                return object("kind", "callback-input", "parameter", name.getNameAsString(), "callbackEvidence", evidence(caller.file, parameter),
                        "bindingCall", raw(parent), "bindingEvidence", evidence(caller.file, parent), "sourceCandidates", declarations,
                        "rule", "Exact Iterable/Stream.forEach input, Wrapper Consumer self type, or unanimous source generic callback/container binding; raw/unbound/conflicting inputs rejected.");
            }
            try {
                Optional<Node> declaration = name.resolve().toAst();
                if (declaration.isPresent()) {
                    Node node = declaration.get(); String file = caller.file;
                    for (TypeInfo type : types.values()) if (node.findCompilationUnit().equals(type.ast.findCompilationUnit())) { file = type.file; break; }
                    return object("kind", "source-value-declaration", "declaration", raw(node), "evidence", evidence(file, node));
                }
            } catch (RuntimeException | StackOverflowError ignored) { }
        }
        return object("kind", scope instanceof ObjectCreationExpr ? "source-constructor-type" : "resolved-expression-or-validated-chain",
                "expression", scope == null ? "this" : raw(scope), "evidence", evidence(caller.file, scope == null ? call : scope));
    }
    private Optional<ResolvedType> noiseReceiver(MethodInfo caller, MethodCallExpr call, int depth) {
        if (call.getScope().isPresent()) return noiseType(caller, call.getScope().get(), depth + 1);
        try { return Optional.of(new com.github.javaparser.resolution.model.typesystem.ReferenceTypeImpl(caller.type.resolve())); }
        catch (RuntimeException | StackOverflowError ignored) { return Optional.empty(); }
    }
    private Optional<ResolvedType> noiseType(MethodInfo caller, Expression expression, int depth) {
        if (depth > MAX_MODELED_EXPRESSION_DEPTH || !noisePending.add(expression)) return Optional.empty();
        Optional<ResolvedType> cached = noiseTypes.get(expression);
        if (cached != null) { noisePending.remove(expression); return cached; }
        Optional<ResolvedType> result = Optional.empty();
        try {
            // Lambda parameters must be bound to the enclosing callback's declared input, not solver guesses.
            if (expression instanceof NameExpr name && lambdaParameter(name) != null) result = noiseLambda(caller, name, depth + 1);
            else try { result = Optional.of(expression.calculateResolvedType()); } catch (RuntimeException | StackOverflowError ignored) { }
            if (result.isEmpty() && expression instanceof EnclosedExpr enclosed) result = noiseType(caller, enclosed.getInner(), depth + 1);
            if (result.isEmpty() && (expression instanceof BinaryExpr || expression instanceof ConditionalExpr)) result = noiseCompound(caller, expression, depth + 1);
            if (expression instanceof MethodCallExpr call) {
                Optional<ResolvedType> receiver = noiseReceiver(caller, call, depth + 1);
                if (receiver.isPresent() && receiver.get().isReferenceType()) {
                    ResolvedReferenceType ref = receiver.get().asReferenceType();
                    if (conditionMember(ref, call)) result = receiver;
                    else {
                        Optional<ResolvedType> accessor = accessorProof(caller, call, ref, depth + 1).map(AccessorProof::type);
                        if (accessor.isPresent()) result = accessor;
                    }
                }
                if (result.isEmpty() || result.get().isTypeVariable()) result = noiseSolveCall(caller, call, receiver, depth + 1);
                if (result.isEmpty()) result = noiseBuilderModel.call(call, caller.type.ast, e -> noiseType(caller, e, depth + 1)).flatMap(LombokBuilderModel.Call::type);
                if (result.isEmpty()) result = expressionType(caller, expression, depth + 1);
            }
            noiseTypes.put(expression, result); return result;
        } finally { noisePending.remove(expression); }
    }
    private Optional<ResolvedType> noiseCompound(MethodInfo caller, Expression expression, int depth) {
        Expression probe = null;
        try {
            String text;
            if (expression instanceof BinaryExpr binary) {
                var left = noiseType(caller, binary.getLeft(), depth + 1); var right = noiseType(caller, binary.getRight(), depth + 1);
                if (left.isEmpty() || right.isEmpty()) return Optional.empty();
                text = (left.get().isNull() ? "null" : typedPlaceholder(left.get())) + " " + binary.getOperator().asString() + " "
                        + (right.get().isNull() ? "null" : typedPlaceholder(right.get()));
            } else {
                ConditionalExpr conditional = expression.asConditionalExpr();
                var condition = noiseType(caller, conditional.getCondition(), depth + 1);
                var then = noiseType(caller, conditional.getThenExpr(), depth + 1); var otherwise = noiseType(caller, conditional.getElseExpr(), depth + 1);
                if (condition.isEmpty() || !condition.get().describe().equals("boolean") || then.isEmpty() || otherwise.isEmpty()) return Optional.empty();
                String t = then.get().isNull() ? "null" : typedPlaceholder(then.get());
                String e = otherwise.get().isNull() ? "null" : typedPlaceholder(otherwise.get());
                text = "true ? " + t + " : " + e;
            }
            var parsed = new JavaParser().parseExpression(text); if (!parsed.isSuccessful()) return Optional.empty();
            probe = parsed.getResult().orElseThrow(); probe.setParentNode(expression.getParentNode().orElseThrow());
            return Optional.of(probe.calculateResolvedType());
        } catch (RuntimeException | StackOverflowError ignored) { return Optional.empty(); }
        finally { if (probe != null) probe.setParentNode(null); }
    }
    private Optional<ResolvedType> noiseSolveCall(MethodInfo caller, MethodCallExpr call, Optional<ResolvedType> receiver, int depth) {
        List<ResolvedType> arguments = new ArrayList<>();
        for (Expression argument : call.getArguments()) {
            Optional<ResolvedType> type = noiseType(caller, argument, depth + 1);
            if (type.isEmpty() || type.get().isVoid()) return Optional.empty();
            arguments.add(type.get());
        }
        MethodCallExpr probe = call;
        try {
            if (call.getScope().isPresent() && receiver.isPresent()) {
                var parsed = new JavaParser().parseType(receiver.get().describe());
                if (!parsed.isSuccessful()) return Optional.empty();
                probe = call.clone(); probe.setScope(new EnclosedExpr(new CastExpr(parsed.getResult().orElseThrow(), new NullLiteralExpr())));
                probe.setParentNode(call.getParentNode().orElseThrow());
            }
            return com.github.javaparser.symbolsolver.javaparsermodel.JavaParserFactory.getContext(probe, solver)
                    .solveMethodAsUsage(call.getNameAsString(), arguments).map(MethodUsage::returnType);
        } catch (RuntimeException | StackOverflowError ignored) { return Optional.empty(); }
        finally { if (probe != call) probe.setParentNode(null); }
    }
    private static Parameter lambdaParameter(NameExpr name) {
        for (Node at = name; at != null; at = at.getParentNode().orElse(null))
            if (at instanceof LambdaExpr lambda) for (Parameter parameter : lambda.getParameters())
                if (parameter.getNameAsString().equals(name.getNameAsString())) return parameter;
        return null;
    }
    private Optional<ResolvedType> noiseLambda(MethodInfo caller, NameExpr name, int depth) {
        Parameter parameter = lambdaParameter(name);
        if (parameter == null) return Optional.empty();
        if (!parameter.getType().isUnknownType()) try { return Optional.of(parameter.getType().resolve()); } catch (RuntimeException ignored) { return Optional.empty(); }
        LambdaExpr lambda = (LambdaExpr) parameter.getParentNode().orElseThrow();
        if (lambda.getParameters().size() != 1 || !(lambda.getParentNode().orElse(null) instanceof MethodCallExpr outer)) return Optional.empty();
        int index = outer.getArguments().indexOf(lambda);
        if (index < 0) return Optional.empty();
        if (outer.getScope().isPresent()) {
            Optional<ResolvedType> receiver = noiseType(caller, outer.getScope().get(), depth + 1);
            if (receiver.isPresent() && receiver.get().isReferenceType()) {
                ResolvedReferenceType ref = receiver.get().asReferenceType();
                if (Set.of("and", "or", "nested", "not").contains(outer.getNameAsString()) && conditionMember(ref, outer)) return receiver;
                if (index == 0 && outer.getArguments().size() == 1) {
                    Set<String> containers = outer.getNameAsString().equals("forEach") ? Set.of("java.lang.Iterable", "java.util.stream.Stream")
                            : outer.getNameAsString().equals("removeIf") ? Set.of("java.util.Collection")
                            : Set.of("filter", "map", "flatMap", "allMatch", "anyMatch", "noneMatch", "peek").contains(outer.getNameAsString()) ? Set.of("java.util.stream.Stream") : Set.of();
                    Optional<ResolvedType> element = genericAncestor(ref, containers, 0);
                    if (element.isPresent()) return element;
                }
            }
        }
        // Source generic callback binding. Every arity-compatible source overload must prove the same input.
        TypeInfo owner = null;
        if (outer.getScope().orElse(null) instanceof NameExpr scope) owner = types.get(sourceTypeName(caller.type, scope.getNameAsString()));
        if (owner == null && outer.getScope().isEmpty()) owner = caller.type;
        if (owner == null || owner.duplicate) return Optional.empty();
        List<ResolvedType> candidates = new ArrayList<>();
        candidate: for (MethodInfo method : owner.methods) {
            if (!method.ast.getNameAsString().equals(outer.getNameAsString()) || method.ast.getParameters().size() != outer.getArguments().size()) continue;
            Type callback = method.ast.getParameter(index).getType();
            if (!callback.isClassOrInterfaceType() || callback.asClassOrInterfaceType().getTypeArguments().isEmpty()) return Optional.empty();
            var ct = callback.asClassOrInterfaceType();
            if (!Set.of("java.util.function.Function", "java.util.function.Consumer", "java.util.function.Predicate").contains(sourceTypeName(owner, ct.getNameWithScope()))) return Optional.empty();
            String variable = ct.getTypeArguments().get().get(0).asString();
            if (method.ast.getTypeParameters().stream().noneMatch(t -> t.getNameAsString().equals(variable))) return Optional.empty();
            List<ResolvedType> bindings = new ArrayList<>();
            for (int i = 0; i < outer.getArguments().size(); i++) {
                if (i == index) continue;
                Type formal = method.ast.getParameter(i).getType();
                Optional<ResolvedType> actual = noiseType(caller, outer.getArgument(i), depth + 1);
                if (actual.isEmpty()) continue;
                if (formal.isArrayType() && !actual.get().isArray()) continue candidate;
                if (formal.isArrayType() && formal.asArrayType().getComponentType().asString().equals(variable) && actual.get().isArray()) bindings.add(actual.get().asArrayType().getComponentType());
                if (!formal.isClassOrInterfaceType() || !actual.get().isReferenceType()) continue;
                var generic = formal.asClassOrInterfaceType();
                if (generic.getTypeArguments().isEmpty()) continue;
                String container = sourceTypeName(owner, generic.getNameWithScope());
                if (container.isEmpty()) try { container = generic.resolve().asReferenceType().getQualifiedName(); } catch (RuntimeException ignored) { }
                final String boundContainer = container;
                for (int j = 0; j < generic.getTypeArguments().get().size(); j++) if (generic.getTypeArguments().get().get(j).asString().equals(variable))
                    genericAncestor(actual.get().asReferenceType(), Set.of(boundContainer), j).ifPresent(bindings::add);
            }
            if (bindings.isEmpty() || bindings.stream().map(ResolvedType::describe).distinct().count() != 1) return Optional.empty();
            candidates.add(bindings.get(0));
        }
        return candidates.isEmpty() || candidates.stream().map(ResolvedType::describe).distinct().count() != 1 ? Optional.empty() : Optional.of(candidates.get(0));
    }
    private Optional<ResolvedType> genericAncestor(ResolvedReferenceType type, Set<String> names, int index) {
        try {
            List<ResolvedReferenceType> lineage = new ArrayList<>(); lineage.add(type); lineage.addAll(type.getAllAncestors());
            for (ResolvedReferenceType ref : lineage) if (names.contains(ref.getQualifiedName()) && ref.typeParametersValues().size() > index) {
                ResolvedType value = ref.typeParametersValues().get(index);
                if (!value.isTypeVariable() && !value.isWildcard()) return Optional.of(value);
            }
        } catch (RuntimeException | StackOverflowError ignored) { }
        return Optional.empty();
    }
    private List<String> wrapperLineage(ResolvedReferenceType type) {
        try {
            List<String> lineage = new ArrayList<>(); lineage.add(type.getQualifiedName());
            type.getAllAncestors().forEach(t -> lineage.add(t.getQualifiedName()));
            return lineage.stream().filter(n -> types.containsKey(n) || n.startsWith("com.baomidou.mybatisplus.core.conditions.")).distinct().toList();
        } catch (RuntimeException | StackOverflowError ignored) { return List.of(); }
    }
    private List<Map<String, Object>> wrapperInheritanceEvidence(ResolvedReferenceType type) {
        List<Map<String, Object>> result = new ArrayList<>();
        for (String name : wrapperLineage(type)) {
            TypeInfo source = types.get(name);
            if (source != null && source.ast instanceof ClassOrInterfaceDeclaration declaration)
                result.add(object("type", name, "evidence", evidence(source.file, declaration), "extends", declaration.getExtendedTypes().stream().map(Node::toString).toList(),
                        "implements", declaration.getImplementedTypes().stream().map(Node::toString).toList()));
            else result.add(object("type", name, "origin", "resolved external classpath declaration/ancestor"));
        }
        return result;
    }
    private List<String> conditionDeclarations(ResolvedReferenceType type, MethodCallExpr call) {
        try { return type.getAllMethods().stream().filter(m -> m.getName().equals(call.getNameAsString())
                && m.declaringType().getQualifiedName().startsWith("com.baomidou.mybatisplus.core.conditions.")
                && (m.getNumberOfParams() == call.getArguments().size() || m.hasVariadicParameter() && call.getArguments().size() >= m.getNumberOfParams() - 1))
                .map(ResolvedMethodDeclaration::getQualifiedSignature).sorted().distinct().toList(); }
        catch (RuntimeException | StackOverflowError ignored) { return List.of(); }
    }
    private boolean conditionMember(ResolvedReferenceType type, MethodCallExpr call) {
        if (!CONDITION_METHODS.contains(call.getNameAsString())) return false;
        List<String> lineage = wrapperLineage(type);
        if (lineage.stream().noneMatch(WRAPPERS::contains)) return false;
        for (String name : lineage) {
            TypeInfo source = types.get(name);
            if (!WRAPPERS.contains(name) && source != null && (source.duplicate || source.methods.stream().anyMatch(m -> m.ast.getNameAsString().equals(call.getNameAsString())))) return false;
        }
        // Prove this member exists on the external family, even when generated method references block overload resolution.
        try {
            return type.getAllMethods().stream().anyMatch(m -> m.getName().equals(call.getNameAsString())
                    && m.declaringType().getQualifiedName().startsWith("com.baomidou.mybatisplus.core.conditions.")
                    && (m.getNumberOfParams() == call.getArguments().size() || m.hasVariadicParameter() && call.getArguments().size() >= m.getNumberOfParams() - 1));
        } catch (RuntimeException | StackOverflowError ignored) { return false; }
    }
    private record AccessorProof(ResolvedType type, Map<String, Object> evidence) { }
    private Optional<AccessorProof> accessorProof(MethodInfo caller, MethodCallExpr call, ResolvedReferenceType receiver, int depth) {
        TypeInfo source = types.get(receiver.getQualifiedName());
        if (source == null || source.duplicate) return Optional.empty();
        List<ResolvedReferenceType> lineage = new ArrayList<>(); lineage.add(receiver);
        try { lineage.addAll(receiver.getAllAncestors()); } catch (RuntimeException | StackOverflowError ignored) { return Optional.empty(); }
        for (ResolvedReferenceType ref : lineage) {
            TypeInfo owner = types.get(ref.getQualifiedName());
            if (owner == null || owner.duplicate) continue;
            List<MethodInfo> declarations = owner.methods.stream().filter(m -> m.ast.getNameAsString().equals(call.getNameAsString()) && m.ast.getParameters().size() == call.getArguments().size()).toList();
            for (FieldDeclaration field : owner.ast.getFields()) for (VariableDeclarator variable : field.getVariables()) {
                if (field.isStatic() || variable.getNameAsString().startsWith("$")) continue;
                String name = variable.getNameAsString(), cap = Character.toUpperCase(name.charAt(0)) + name.substring(1);
                boolean bool = variable.getType().asString().equals("boolean");
                String getter = bool ? (name.matches("is[A-Z].*") ? name : "is" + cap) : "get" + cap;
                String setter = "set" + (bool && name.matches("is[A-Z].*") ? name.substring(2) : cap);
                boolean get = call.getArguments().isEmpty() && call.getNameAsString().equals(getter);
                boolean set = call.getArguments().size() == 1 && call.getNameAsString().equals(setter) && !field.isFinal();
                if (!get && !set) continue;
                try {
                    Optional<ResolvedType> fieldType = ref.getFieldType(name);
                    if (fieldType.isEmpty()) continue;
                    if (set) {
                        Optional<ResolvedType> arg = noiseType(caller, call.getArgument(0), depth + 1);
                        if (arg.isEmpty() || !fieldType.get().isAssignableBy(arg.get())) continue;
                    }
                    boolean lombok = declarations.isEmpty() && generatedAccessor(owner.ast, field, get) && computeAccessorOptions(owner, field).isPresent();
                    boolean handwritten = declarations.size() == 1 && trivialAccessor(declarations.get(0).ast, name, get);
                    if (!lombok && !handwritten) continue;
                    if (handwritten && set) {
                        ResolvedType parameterType = ref.useThisTypeParametersOnTheGivenType(declarations.get(0).ast.getParameter(0).getType().resolve());
                        if (!parameterType.isAssignableBy(noiseType(caller, call.getArgument(0), depth + 1).orElseThrow())) continue;
                    }
                    ResolvedType result = handwritten ? ref.useThisTypeParametersOnTheGivenType(declarations.get(0).ast.getType().resolve())
                            : get ? fieldType.get() : computeAccessorOptions(owner, field).orElseThrow().chain() ? receiver : ResolvedVoidType.INSTANCE;
                    return Optional.of(new AccessorProof(result, object("category", "accessor", "receiverType", receiver.describe(),
                            "receiverExpression", call.getScope().map(Node::toString).orElse("this"), "declaringType", owner.name,
                            "field", name, "fieldType", fieldType.get().describe(), "fieldEvidence", evidence(owner.file, variable),
                            "declarationEvidence", evidence(owner.file, handwritten ? declarations.get(0).ast : field),
                            "mechanism", handwritten ? "Source trivial field getter/setter body" : "Source field plus positively identified Lombok accessor/configuration", "inheritance", lineage.stream().map(ResolvedReferenceType::getQualifiedName).toList())));
                } catch (RuntimeException | StackOverflowError ignored) { }
            }
            if (!declarations.isEmpty()) return Optional.empty();
        }
        return Optional.empty();
    }
    private static boolean trivialAccessor(MethodDeclaration method, String field, boolean getter) {
        if (method.isStatic() || method.getBody().isEmpty()) return false;
        var statements = method.getBody().get().getStatements();
        if (getter && statements.size() == 1 && statements.get(0).isReturnStmt())
            return statements.get(0).asReturnStmt().getExpression().map(e -> fieldRead(e, field)).orElse(false);
        if (!getter && (statements.size() == 1 || statements.size() == 2) && statements.get(0).isExpressionStmt()
                && statements.get(0).asExpressionStmt().getExpression() instanceof AssignExpr assign && assign.getOperator() == AssignExpr.Operator.ASSIGN
                && assign.getTarget() instanceof FieldAccessExpr target && target.getScope().isThisExpr() && target.getNameAsString().equals(field)
                && assign.getValue() instanceof NameExpr value && value.getNameAsString().equals(method.getParameter(0).getNameAsString()))
            return statements.size() == 1 && method.getType().isVoidType() || statements.size() == 2 && statements.get(1).isReturnStmt()
                    && statements.get(1).asReturnStmt().getExpression().map(Expression::isThisExpr).orElse(false);
        return false;
    }
    private static boolean fieldRead(Expression expression, String field) {
        return expression instanceof NameExpr name && name.getNameAsString().equals(field)
                || expression instanceof FieldAccessExpr access && access.getScope().isThisExpr() && access.getNameAsString().equals(field);
    }

    private static final Set<String> MAPPER_CONTRACTS = Set.of(BASE_MAPPER, "com.github.yulichang.base.MPJBaseMapper");
    private String sourceTypeName(TypeInfo owner, String simple) {
        if (types.containsKey(simple) || simple.contains(".")) return simple;
        CompilationUnit unit = owner.ast.findCompilationUnit().orElseThrow();
        List<String> explicit = unit.getImports().stream().filter(i -> !i.isStatic() && !i.isAsterisk()
                && i.getName().getIdentifier().equals(simple)).map(i -> i.getNameAsString()).toList();
        if (explicit.size() == 1) return explicit.get(0);
        String local = unit.getPackageDeclaration().map(p -> p.getNameAsString() + ".").orElse("") + simple;
        if (types.containsKey(local)) return local;
        List<String> stars = unit.getImports().stream().filter(i -> !i.isStatic() && i.isAsterisk())
                .map(i -> i.getNameAsString() + "." + simple).filter(n -> {
                    if (types.containsKey(n)) return true;
                    try { return solver.tryToSolveType(n).isSolved(); } catch (RuntimeException | StackOverflowError ignored) { return false; }
                }).toList();
        return stars.size() == 1 ? stars.get(0) : "";
    }
    private boolean sourceExtendsMapper(TypeInfo source, Set<String> active) {
        if (source == null || source.duplicate || !active.add(source.name)
                || !(source.ast instanceof ClassOrInterfaceDeclaration declaration) || !declaration.isInterface()) return false;
        try {
            for (var parent : declaration.getExtendedTypes()) {
                String name = sourceTypeName(source, parent.getNameWithScope());
                if (MAPPER_CONTRACTS.contains(name) || sourceExtendsMapper(types.get(name), active)) return true;
            }
            return false;
        } finally { active.remove(source.name); }
    }
    private boolean siteFrameworkOwner(String owner) {
        return isMapperBase(owner);
    }
    private String siteEntity(TypeInfo type) {
        String resolved = mapperEntity(type);
        if (!resolved.isEmpty()) return resolved;
        SortedSet<String> entities = new TreeSet<>();
        sourceMapperEntities(type, Map.of(), entities, new HashSet<>());
        return entities.size() == 1 ? entities.first() : "";
    }
    /** Substitute every generic slot through source-declared ancestry; never assume entity is
     * the first parameter of a custom interface (e.g. Extension<VO, Entity>). */
    private void sourceMapperEntities(TypeInfo source, Map<String,String> bindings,
                                      Set<String> entities, Set<String> active) {
        if (source == null || source.duplicate || !active.add(source.name)
                || !(source.ast instanceof ClassOrInterfaceDeclaration declaration) || !declaration.isInterface()) return;
        try {
            for (var parent : declaration.getExtendedTypes()) {
                String owner = sourceTypeName(source, parent.getNameWithScope());
                List<Type> arguments = parent.getTypeArguments().map(ArrayList::new).orElseGet(ArrayList::new);
                List<String> values = arguments.stream().map(argument -> {
                    if (!argument.isClassOrInterfaceType() || argument.asClassOrInterfaceType().getTypeArguments().isPresent()) return "";
                    String simple = argument.asClassOrInterfaceType().getNameWithScope();
                    return bindings.getOrDefault(simple, sourceTypeName(source, simple));
                }).toList();
                if (MAPPER_CONTRACTS.contains(owner)) {
                    if (values.size() == 1 && types.containsKey(values.get(0)) && !types.get(values.get(0)).duplicate)
                        entities.add(values.get(0));
                    continue;
                }
                TypeInfo next = types.get(owner);
                if (next == null || !(next.ast instanceof ClassOrInterfaceDeclaration nextDeclaration)
                        || nextDeclaration.getTypeParameters().size() != values.size()) continue;
                Map<String,String> substitutions = new HashMap<>();
                for (int i = 0; i < values.size(); i++) substitutions.put(nextDeclaration.getTypeParameter(i).getNameAsString(), values.get(i));
                sourceMapperEntities(next, substitutions, entities, active);
            }
        } finally { active.remove(source.name); }
    }
    private Optional<MapperInfo> siteMapper(TypeInfo type) {
        Optional<MapperInfo> previous = mapper(type);
        if (previous.isPresent()) return previous;
        TypeInfo entity = types.get(siteEntity(type));
        if (entity == null || entity.duplicate) return Optional.empty();
        Optional<AnnotationExpr> table = annotation(entity.ast, TABLE_NAME);
        if (table.isEmpty()) return Optional.empty();
        Expression value = table.get() instanceof SingleMemberAnnotationExpr single ? single.getMemberValue()
                : table.get() instanceof NormalAnnotationExpr normal ? normal.getPairs().stream().filter(p -> p.getNameAsString().equals("value"))
                    .map(MemberValuePair::getValue).findFirst().orElse(null) : null;
        return value instanceof StringLiteralExpr literal && !literal.asString().isBlank()
                ? Optional.of(new MapperInfo(literal.asString(), evidence(entity.file, table.get()))) : Optional.empty();
    }
    /** Infer an untyped lambda parameter only from source-declared shared generic variables.
     * E.g. Collection<T>, Function<T,U>; all applicable source overloads must agree. */
    private Optional<ResolvedType> lambdaArgumentType(MethodInfo caller, Expression argument) {
        Optional<ResolvedType> resolved = expressionType(caller, argument, 0);
        if (!(argument instanceof NameExpr name)) return resolved;
        LambdaExpr lambda = argument.findAncestor(LambdaExpr.class).orElse(null);
        if (lambda == null || lambda.getParameters().size() != 1
                || !lambda.getParameter(0).getNameAsString().equals(name.getNameAsString())) return resolved;
        Node parent = lambda.getParentNode().orElse(null);
        if (!(parent instanceof MethodCallExpr outer)) return Optional.empty();
        int callbackIndex = outer.getArguments().indexOf(lambda);
        if (callbackIndex < 0) return Optional.empty();
        TypeInfo owner = null;
        if (outer.getScope().isPresent() && outer.getScope().get() instanceof NameExpr scope)
            owner = types.get(sourceTypeName(caller.type, scope.getNameAsString()));
        if (owner == null) return Optional.empty();
        List<MethodInfo> overloads = owner.methods.stream().filter(m -> m.ast.getNameAsString().equals(outer.getNameAsString())
                && m.ast.getParameters().size() == outer.getArguments().size()).toList();
        List<ResolvedType> proofs = new ArrayList<>();
        for (MethodInfo overload : overloads) {
            Type callback = overload.ast.getParameter(callbackIndex).getType();
            if (!callback.isClassOrInterfaceType()) continue;
            var callbackType = callback.asClassOrInterfaceType();
            if (!Set.of("java.util.function.Function", "java.util.function.Consumer", "java.util.function.Predicate")
                    .contains(sourceTypeName(owner, callbackType.getNameWithScope()))
                    || callbackType.getTypeArguments().isEmpty()) continue;
            String variable = callbackType.getTypeArguments().get().get(0).toString();
            if (!overload.ast.getTypeParameters().stream().anyMatch(p -> p.getNameAsString().equals(variable))) continue;
            for (int i = 0; i < outer.getArguments().size(); i++) {
                if (i == callbackIndex) continue;
                Type input = overload.ast.getParameter(i).getType();
                if (!input.isClassOrInterfaceType()) continue;
                var generic = input.asClassOrInterfaceType();
                if (!Set.of("java.util.Collection", "java.util.List", "java.util.Set", "java.lang.Iterable")
                        .contains(sourceTypeName(owner, generic.getNameWithScope())) || generic.getTypeArguments().isEmpty()
                        || generic.getTypeArguments().get().size() != 1 || !generic.getTypeArguments().get().get(0).toString().equals(variable)) continue;
                Optional<ResolvedType> actual = expressionType(caller, outer.getArgument(i), 0);
                if (actual.isPresent() && actual.get().isReferenceType()) {
                    var reference = actual.get().asReferenceType();
                    List<com.github.javaparser.resolution.types.ResolvedReferenceType> lineage = new ArrayList<>();
                    lineage.add(reference); lineage.addAll(reference.getAllAncestors());
                    for (var item : lineage) if (item.getQualifiedName().equals("java.util.Collection") && item.typeParametersValues().size() == 1)
                        proofs.add(item.typeParametersValues().get(0));
                }
            }
        }
        return proofs.isEmpty() || proofs.stream().map(ResolvedType::describe).distinct().count() != 1
                ? Optional.empty() : Optional.of(proofs.get(0));
    }

    private MethodInfo generatedTarget(MethodInfo caller, MethodCallExpr call) {
        try {
            MethodInfo resolved = sourceMethod(call.resolve());
            if (resolved != null && generatedType(resolved.type) && resolved.ast.getBody().isEmpty()) return resolved;
        } catch (RuntimeException | StackOverflowError ignored) { }
        Optional<ResolvedType> receiver = receiverType(caller, call);
        TypeInfo type = receiver.filter(ResolvedType::isReferenceType)
                .map(t -> types.get(t.asReferenceType().getQualifiedName())).orElse(call.getScope().isEmpty() ? caller.type : null);
        if (type == null || type.duplicate || !generatedType(type)) return null;
        List<MethodInfo> candidates = type.methods.stream().filter(m -> m.ast.getBody().isEmpty()
                && m.ast.getNameAsString().equals(call.getNameAsString()) && m.ast.getParameters().size() == call.getArguments().size())
                .filter(m -> {
                    try {
                        for (int i = 0; i < call.getArguments().size(); i++) {
                            Optional<ResolvedType> arg = lambdaArgumentType(caller, call.getArgument(i));
                            if (arg.isEmpty() || !m.ast.getParameter(i).getType().resolve().isAssignableBy(arg.get())) return false;
                        }
                        return true;
                    } catch (RuntimeException | StackOverflowError ignored) { return false; }
                }).toList();
        return candidates.size() == 1 ? candidates.get(0) : null;
    }
    private static boolean generatedType(TypeInfo type) {
        return type.isInterface() && (hasAnnotation(type.ast, "org.mapstruct.Mapper")
                || hasAnnotation(type.ast, "org.apache.ibatis.annotations.Mapper"));
    }
    private boolean frameworkCall(MethodInfo caller, MethodCallExpr call) {
        try {
            if (siteFrameworkOwner(call.resolve().declaringType().getQualifiedName())) return true;
        } catch (RuntimeException | StackOverflowError ignored) { }
        Optional<ResolvedType> receiver = receiverType(caller, call);
        if (receiver.isEmpty() || !receiver.get().isReferenceType()) return false;
        TypeInfo source = types.get(receiver.get().asReferenceType().getQualifiedName());
        return source != null && siteMapper(source).isPresent()
                && overloadIndependentMapperAccess.resolve(receiver.get().asReferenceType(), call.getNameAsString(), call.getArguments().size()).isPresent();
    }
    private boolean libraryCall(MethodInfo caller, MethodCallExpr call) {
        Optional<ResolvedType> receiver = receiverType(caller, call);
        try {
            ResolvedMethodDeclaration declaration = call.resolve();
            String declaring = declaration.declaringType().getQualifiedName();
            if (!types.containsKey(declaring)) {
                // A third-party parent method on a project receiver is not a library leaf.
                boolean projectReceiver = receiver.isPresent() && receiver.get().isReferenceType()
                        && types.containsKey(receiver.get().asReferenceType().getQualifiedName());
                return !isMapperBase(declaring) && !projectReceiver;
            }
        } catch (RuntimeException | StackOverflowError ignored) { }
        return receiver.isPresent() && receiver.get().isReferenceType()
                && !types.containsKey(receiver.get().asReferenceType().getQualifiedName())
                && !isMapperBase(receiver.get().asReferenceType().getQualifiedName());
    }
    private boolean callbackCovered(MethodInfo caller, String owner, MethodCallExpr call, List<Map<String, Object>> relations) {
        List<Node> callbacks = new ArrayList<>();
        for (Expression arg : call.getArguments()) {
            callbacks.addAll(arg.findAll(LambdaExpr.class)); callbacks.addAll(arg.findAll(MethodReferenceExpr.class));
        }
        boolean business = false;
        for (Node callback : callbacks) {
            for (MethodCallExpr inner : callback.findAll(MethodCallExpr.class)) {
                Map<String, Object> at = evidence(caller.file, inner);
                MethodInfo innerTarget = null;
                try { innerTarget = sourceMethod(inner.resolve()); } catch (RuntimeException | StackOverflowError ignored) { }
                final String targetId = innerTarget == null ? "" : innerTarget.id();
                boolean covered = relations.stream().anyMatch(e -> owner.equals(e.get("from")) && targetId.equals(e.get("to"))
                        && "calls".equals(e.get("kind")) && edgeAt(e, at));
                if (covered) business = true;
                else if (!libraryCall(caller, inner) && lombokAccessor(caller, inner).isEmpty()) return false;
            }
            if (callback instanceof MethodReferenceExpr reference) {
                MethodInfo referenced = null;
                try { referenced = sourceMethod(reference.resolve()); } catch (RuntimeException | StackOverflowError ignored) { }
                final String referencedId = referenced == null ? "" : referenced.id();
                boolean covered = relations.stream().anyMatch(e -> owner.equals(e.get("from")) && referencedId.equals(e.get("to")) && "calls".equals(e.get("kind"))
                        && edgeAt(e, evidence(caller.file, reference)));
                if (!covered) return false;
                business = true;
            }
        }
        return business;
    }
    private static boolean contains(Map<String, Object> outer, Map<String, Object> inner) {
        return outer.get("file").equals(inner.get("file"))
                && ((Number) outer.get("startLine")).intValue() <= ((Number) inner.get("startLine")).intValue()
                && ((Number) outer.get("endLine")).intValue() >= ((Number) inner.get("endLine")).intValue();
    }
    private static boolean edgeAt(Map<String, Object> edge, Map<String, Object> at) {
        return at.equals(edge.get("evidence")) || (edge.get("evidences") instanceof List<?> values && values.contains(at));
    }
    // Edges historically have no id field. Expose a reversible, unambiguous JSON tuple reference.
    private static String relationId(Map<String, Object> edge) {
        try { return new com.fasterxml.jackson.databind.ObjectMapper().writeValueAsString(List.of(edge.get("from"), edge.get("to"), edge.get("kind"))); }
        catch (java.io.IOException impossible) { throw new IllegalStateException(impossible); }
    }
    private static Map<Object, List<Map<String, Object>>> relationsByFrom(List<Map<String, Object>> relations) {
        Map<Object, List<Map<String, Object>>> byFrom = new HashMap<>();
        for (Map<String, Object> relation : relations)
            byFrom.computeIfAbsent(relation.get("from"), ignored -> new ArrayList<>(1)).add(relation);
        return byFrom;
    }

    private static void appendRelation(List<Map<String, Object>> relations, Map<Object, List<Map<String, Object>>> byFrom,
                                       String from, String to, String kind,
                                       Map<String, Object> at, String operation, List<String> candidates) {
        List<Map<String, Object>> bucket = byFrom.getOrDefault(from, List.of());
        boolean existing = bucket.stream().anyMatch(e -> from.equals(e.get("from")) && to.equals(e.get("to")) && kind.equals(e.get("kind")) && edgeAt(e, at));
        if (existing) return;
        Map<String, Edge> newEdges = new TreeMap<>();
        dataEdge(newEdges, from, to, kind, "certain", at, operation, candidates);
        Map<String, Object> addition = newEdges.values().iterator().next().json();
        // Preserve an existing edge's fields and append only its additional source point.
        Optional<Map<String, Object>> old = bucket.stream().filter(e -> from.equals(e.get("from")) && to.equals(e.get("to")) && kind.equals(e.get("kind"))).findFirst();
        if (old.isPresent()) {
            List<Map<String, Object>> points = new ArrayList<>(); points.add(map(old.get().get("evidence")));
            if (old.get().get("evidences") != null) points.addAll(maps(old.get().get("evidences")));
            points.add(at); points = new ArrayList<>(new LinkedHashSet<>(points)); points.sort(Comparator.comparing(CallChainAnalyzer::evidenceKey));
            old.get().put("evidences", points);
        } else {
            relations.add(addition);
            byFrom.computeIfAbsent(from, ignored -> new ArrayList<>(1)).add(addition);
        }
    }

    private static Optional<AnnotationExpr> annotation(com.github.javaparser.ast.nodeTypes.NodeWithAnnotations<?> node, String name) {
        return node.getAnnotations().stream().filter(a -> annotationMatches(a, name)).findFirst();
    }
    private static boolean hasAnnotation(com.github.javaparser.ast.nodeTypes.NodeWithAnnotations<?> node, String name) {
        return annotation(node, name).isPresent();
    }
    static boolean annotationMatches(AnnotationExpr annotation, String name) {
        if (annotation.getNameAsString().equals(name)) return true;
        if (!annotation.getNameAsString().equals(name.substring(name.lastIndexOf('.') + 1))) return false;
        try { return annotation.resolve().getQualifiedName().equals(name); }
        catch (RuntimeException | StackOverflowError ignored) {
            Optional<CompilationUnit> unit = annotation.findCompilationUnit();
            if (unit.isEmpty()) return false;
            String simple = annotation.getNameAsString();
            if (unit.get().findAll(TypeDeclaration.class).stream().anyMatch(t -> t.getNameAsString().equals(simple))) return false;
            List<ImportDeclaration> imports = unit.get().getImports().stream().filter(i -> !i.isStatic() && !i.isAsterisk()
                    && i.getName().getIdentifier().equals(simple)).toList();
            // An explicit, unambiguous qualified import also establishes annotation identity when its jar is absent.
            return imports.size() == 1 && imports.get(0).getNameAsString().equals(name);
        }
    }

    private void edge(String from, String to, String kind, String certainty, Map<String, Object> evidence, String operation) {
        String key = from + "\u0000" + to + "\u0000" + kind;
        Edge edge = edges.computeIfAbsent(key, k -> new Edge(from, to, kind, "derived", certainty));
        edge.add(certainty, evidence, operation);
    }
    private void seedCached(String stage) {
        boolean tests = stage.equals("tests");
        for (String kind : List.of("nodes", "edges", "diagnostics")) for (Map<String,Object> record : AnalysisReuse.records(stage, kind)) {
            Map<String,Object> citation=map(record.get("evidence"));
            String file = citation==null ? "" : Objects.toString(citation.get("file"), "");
            if (tests && !file.matches("(?:.*/)?src/test/java/.*")) continue;
            if (kind.equals("nodes")) nodes.putIfAbsent((String) record.get("id"), new LinkedHashMap<>(record));
            else if (kind.equals("diagnostics")) diagnostics.add(new LinkedHashMap<>(record));
            else {
                String from=(String)record.get("from"), to=(String)record.get("to"), relation=(String)record.get("kind");
                String key=from+"\u0000"+to+"\u0000"+relation+(record.containsKey("mocked")?"\u0000"+record.get("mocked"):"");
                Edge edge=edges.computeIfAbsent(key,k->new Edge(from,to,relation,(String)record.get("origin"),(String)record.get("certainty")));
                edge.add((String)record.get("certainty"),map(record.get("evidence")),(String)record.get("operation"));
                if(record.containsKey("evidences")) for(Map<String,Object> e:maps(record.get("evidences")))edge.add(edge.certainty,e,null);
                if(record.containsKey("operations"))for(Object op:(List<?>)record.get("operations"))edge.operations.add((String)op);
                if(record.containsKey("candidates"))for(Object candidate:(List<?>)record.get("candidates"))edge.candidates.add((String)candidate);
                edge.async=Boolean.TRUE.equals(record.get("async"));
                edge.mocked=record.containsKey("mocked")?(Boolean)record.get("mocked"):null;
                edge.trigger=(String)record.get("trigger");edge.rule=(String)record.get("rule");
            }
        }
    }

    private void addExistingEdge(Map<String, Object> input) {
        String from = (String) input.get("from"), to = (String) input.get("to"), kind = (String) input.get("kind");
        Edge edge = edges.computeIfAbsent(from + "\u0000" + to + "\u0000" + kind,
                k -> new Edge(from, to, kind, (String) input.get("origin"), (String) input.get("certainty")));
        edge.add((String) input.get("certainty"), map(input.get("evidence")), (String) input.get("operation"));
        if (input.containsKey("interfaceMappings")) edge.interfaceMappings = maps(input.get("interfaceMappings"));
        if (input.containsKey("evidences")) for (Map<String, Object> e : maps(input.get("evidences"))) edge.add(edge.certainty, e, null);
        if (input.containsKey("operations")) for (Object op : (List<?>) input.get("operations")) edge.operations.add((String) op);
        if (input.containsKey("candidates")) for (Object candidate : (List<?>) input.get("candidates")) edge.candidates.add((String) candidate);
        if ("calls".equals(kind) && Boolean.TRUE.equals(input.get("async"))) edge.async = true;
    }
    private static final class Edge {
        final String from, to, kind, origin;
        String certainty;
        boolean async;
        List<Map<String, Object>> interfaceMappings;
        String trigger, rule;
        Boolean mocked;
        final SortedMap<String, Map<String, Object>> evidences = new TreeMap<>();
        final SortedSet<String> operations = new TreeSet<>();
        final SortedSet<String> candidates = new TreeSet<>();
        Edge(String from, String to, String kind, String origin, String certainty) {
            this.from = from; this.to = to; this.kind = kind; this.origin = origin; this.certainty = certainty;
        }
        void add(String value, Map<String, Object> evidence, String operation) {
            if (rank(value) > rank(certainty)) certainty = value;
            evidences.put(evidenceKey(evidence), evidence);
            if (operation != null) operations.add(operation);
        }
        Map<String, Object> json() {
            Map<String, Object> result = object("from", from, "to", to, "kind", kind, "origin", origin, "certainty", certainty,
                    "evidence", evidences.get(evidences.firstKey()));
            if (!operations.isEmpty()) result.put("operation", operations.size() == 1 ? operations.first() : "unknown");
            if (evidences.size() > 1) result.put("evidences", new ArrayList<>(evidences.values()));
            if (operations.size() > 1) result.put("operations", new ArrayList<>(operations));
            if (!candidates.isEmpty()) {
                result.put("resolution", "overload_independent");
                result.put("candidates", new ArrayList<>(candidates));
            }
            if (interfaceMappings != null) result.put("interfaceMappings", interfaceMappings);
            if (mocked != null) result.put("mocked", mocked);
            if (async) result.put("async", true);
            if (trigger != null) { result.put("trigger", trigger); result.put("rule", rule); }
            return result;
        }
        static int rank(String certainty) { return "unresolved".equals(certainty) ? 2 : "ambiguous".equals(certainty) ? 1 : 0; }
    }

    private final class TypeInfo {
        final String name, file;
        final TypeDeclaration<?> ast;
        final List<MethodInfo> methods = new ArrayList<>();
        final boolean testSource;
        final ObjectCreationExpr anonymous;
        boolean duplicate;
        TypeInfo(String name, String file, TypeDeclaration<?> ast, boolean testSource) {
            this(name, file, ast, testSource, null);
        }
        TypeInfo(String name, String file, TypeDeclaration<?> ast, boolean testSource, ObjectCreationExpr anonymous) {
            this.name = name; this.file = file; this.ast = ast; this.testSource = testSource; this.anonymous = anonymous;
        }
        boolean isInterface() { return anonymous == null && ast instanceof ClassOrInterfaceDeclaration c && c.isInterface(); }
        boolean isConcrete() {
            if (anonymous != null) return false; // Never broaden named-interface implementation discovery.
            if (ast instanceof ClassOrInterfaceDeclaration c) return !c.isInterface() && !c.isAbstract();
            return ast instanceof EnumDeclaration || ast instanceof RecordDeclaration;
        }
        ResolvedReferenceTypeDeclaration resolve() {
            if (anonymous != null) return new com.github.javaparser.symbolsolver.javaparsermodel.declarations.JavaParserAnonymousClassDeclaration(anonymous, solver);
            if (ast instanceof ClassOrInterfaceDeclaration c) return c.resolve();
            if (ast instanceof EnumDeclaration e) return e.resolve();
            if (ast instanceof RecordDeclaration r) return r.resolve();
            if (ast instanceof AnnotationDeclaration a) return a.resolve();
            throw new UnsupportedOperationException("Unsupported source type");
        }
    }
    private final class MethodInfo {
        final TypeInfo type;
        final String file;
        final MethodDeclaration ast;
        List<String> params;
        boolean paramsResolved = true;
        String id;
        MethodInfo(TypeInfo type, MethodDeclaration ast) { this.type = type; this.file = type.file; this.ast = ast; }
        String oldId() {
            return "java:" + type.name + "#" + ast.getNameAsString() + "(" + String.join(",", ast.getParameters().stream()
                    .map(p -> rawErased(p.getType()) + (p.isVarArgs() ? "..." : "")).toList()) + ")";
        }
        String locationKey() { return location(type.name, ast) + "\u0000" + file; }
        String id() {
            if (id == null) {
                params = new ArrayList<>();
                for (Parameter p : ast.getParameters()) {
                    try { params.add(erased(p.getType().resolve()) + (p.isVarArgs() ? "[]" : "")); }
                    catch (RuntimeException | StackOverflowError failure) {
                        params.add(rawErased(p.getType()) + (p.isVarArgs() ? "[]" : "")); paramsResolved = false;
                    }
                }
                id = "java:" + type.name + "#" + ast.getNameAsString() + "(" + String.join(",", params) + ")";
                if (!paramsResolved) diagnostic("PARAM_TYPE_UNRESOLVED", "Method parameter type could not be resolved.", evidence());
            }
            return id;
        }
        Map<String, Object> evidence() { return CallChainAnalyzer.evidence(file, ast); }
        Map<String, Object> json() {
            return object("id", id(), "kind", "symbol", "symbolKind", "method", "className", type.name,
                    "methodName", ast.getNameAsString(), "paramTypes", params, "paramTypesResolved", paramsResolved, "evidence", evidence());
        }
    }
    private static String erased(ResolvedType type) {
        if (type.isArray()) return erased(type.asArrayType().getComponentType()) + "[]";
        if (type.isReferenceType()) return type.asReferenceType().getQualifiedName();
        return type.erasure().describe();
    }
    private static String rawErased(Type type) {
        Type copy = type.clone();
        copy.walk(n -> {
            if (n instanceof NodeWithTypeArguments<?> t) t.removeTypeArguments();
            if (n instanceof Type t) t.getAnnotations().clear();
        });
        return copy.toString();
    }
    private static String location(String owner, MethodDeclaration method) {
        return owner + "#" + method.getNameAsString() + ":" + method.getBegin().orElseThrow().line + ":" + method.getBegin().orElseThrow().column;
    }
    private static boolean containsConfigurationPayload(Node node) {
        return node.findAll(MethodCallExpr.class).stream().anyMatch(call -> call.getNameAsString().equals("getProperty"))
                || node.findAll(AnnotationExpr.class).stream().anyMatch(annotation -> {
                    String name = annotation.getName().getIdentifier();
                    return name.equals("Value") || name.equals("ConfigurationProperties") || name.startsWith("Nacos") || name.startsWith("Apollo");
                });
    }
    private static String raw(Node node) { return node.getTokenRange().map(Object::toString).orElseGet(node::toString); }
    private static Map<String, Object> evidence(String file, Node node) {
        return object("file", file, "startLine", node.getBegin().orElseThrow().line, "endLine", node.getEnd().orElseThrow().line);
    }
    private static String evidenceKey(Map<String, Object> evidence) { return IndexDocument.evidenceKey(evidence); }
    private void diagnostic(String code, String message, Map<String, Object> evidence) {
        diagnostics.add(object("code", code, "message", message, "evidence", evidence));
    }
    private String relative(Path path) { return root.relativize(path).toString().replace('\\', '/'); }
    private static boolean segment(Path path, String value) { for (Path p : path) if (p.toString().equals(value)) return true; return false; }
    private static boolean forbidden(Path path) { return segment(path, "target") || segment(path, ".git") || segment(path, "classes"); }
    private void rejectLinks(Path path) throws IOException {
        Path at = root;
        for (Path segment : root.relativize(path)) {
            at = at.resolve(segment);
            if (Files.isSymbolicLink(at)) throw new IOException("Symbolic links in source roots are not supported");
        }
    }
    @SuppressWarnings("unchecked") private static Map<String, Object> map(Object value) { return (Map<String, Object>) value; }
    @SuppressWarnings("unchecked") private static List<Map<String, Object>> maps(Object value) { return (List<Map<String, Object>>) value; }
}
