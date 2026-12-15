package io.traqen.javaindex;

import java.io.IOException;
import java.io.OutputStream;
import java.nio.charset.StandardCharsets;
import java.nio.file.*;
import java.util.*;
import io.traqen.javaindex.WorkspacePaths.Failure;
import static io.traqen.javaindex.WorkspacePaths.Reason.*;

public final class Main {
    private Main() { }
    public static void main(String[] args) {
        int code = exitCode(args, System.err);
        if (code != 0) System.exit(code);
    }

    static int exitCode(String[] args, java.io.PrintStream error) {
        try { run(args); return 0; }
        catch (IOException | IllegalArgumentException e) {
            printSafeFailure(e, error);
            return 2;
        }
    }

    // Fixed strings only: never print messages, causes, filenames or line numbers.
    // Keep in sync with java-diagnostics.js and java_failure.py.
    private static final Set<String> DIAGNOSTIC_FRAMES = Set.of(
            "java.util.Arrays.copyOf",
            "java.util.Arrays.copyOfRange",
            "java.util.HashMap.resize",
            "java.util.HashMap.newNode",
            "java.util.HashMap.putVal",
            "io.traqen.javaindex.Main.run",
            "io.traqen.javaindex.Main.runInternal",
            "io.traqen.javaindex.Main.validateOutput",
            "io.traqen.javaindex.Main.writeAtomically",
            "io.traqen.javaindex.Main.git",
            "io.traqen.javaindex.Main$StagedOutput.write",
            "io.traqen.javaindex.Main$StagedOutput.replace",
            "io.traqen.javaindex.CallChainAnalyzer.analyze",
            "io.traqen.javaindex.CallChainAnalyzer.run",
            "io.traqen.javaindex.CallChainAnalyzer.indexType",
            "io.traqen.javaindex.CallChainAnalyzer.drainMethods",
            "io.traqen.javaindex.CallChainAnalyzer.visit",
            "io.traqen.javaindex.CallChainAnalyzer.resolveCall",
            "io.traqen.javaindex.CallChainAnalyzer.analyzeCall",
            "io.traqen.javaindex.CallChainAnalyzer.implementations",
            "io.traqen.javaindex.CallChainAnalyzer.dataOperations",
            "io.traqen.javaindex.CallChainAnalyzer.classifyNoise",
            "io.traqen.javaindex.ConfigLinkage.enrich",
            "io.traqen.javaindex.ConfigLinkage.run",
            "io.traqen.javaindex.ConfigLinkage.declarations",
            "io.traqen.javaindex.ConfigLinkage.expand",
            "io.traqen.javaindex.ConfigLinkage.fieldRead",
            "io.traqen.javaindex.ConfigLinkage.environment",
            "io.traqen.javaindex.ConfigLinkage.getter",
            "io.traqen.javaindex.IndexDocument.object",
            "io.traqen.javaindex.IndexDocument.bytes",
            "io.traqen.javaindex.IndexDocument.write",
            "io.traqen.javaindex.IndexDocument.document",
            "io.traqen.javaindex.SourceAstCache.pin",
            "io.traqen.javaindex.SourceAstCache.solver",
            "io.traqen.javaindex.SourceAstCache.bounded",
            "io.traqen.javaindex.SourceAstCache$ParsedFilesCache.pin",
            "io.traqen.javaindex.SourceAstCache$ParsedFilesCache.sameSnapshot",
            "io.traqen.javaindex.SourceAstCache$ParsedFilesCache.put",
            "io.traqen.javaindex.SourceAstCache$ParsedFilesCache.get",
            "java.lang.AbstractStringBuilder.ensureCapacityInternal",
            "java.lang.AbstractStringBuilder.append",
            "java.lang.StringBuilder.append",
            "java.lang.ClassLoader.defineClass1",
            "java.lang.ClassLoader.defineClass",
            "java.security.SecureClassLoader.defineClass",
            "jdk.internal.loader.BuiltinClassLoader.defineClass",
            "jdk.internal.loader.BuiltinClassLoader.loadClassOrNull",
            "io.traqen.javaindex.Main.main",
            "com.github.javaparser.JavaParser.parse",
            "com.github.javaparser.StaticJavaParser.parse",
            "com.github.javaparser.GeneratedJavaParser.CompilationUnit",
            "com.github.javaparser.symbolsolver.resolution.typesolvers.JavaParserTypeSolver.<init>",
            "com.github.javaparser.symbolsolver.resolution.typesolvers.CombinedTypeSolver.tryToSolveType",
            "com.github.javaparser.symbolsolver.javaparsermodel.JavaParserFacade.solveMethodAsUsage");

    static void printSafeFailure(Exception failure, java.io.PrintStream output) {
        if (failure instanceof Failure pathFailure) output.println("java.io.IOException: TRAQEN_PATH_" + pathFailure.reason.name());
        else output.println(failure instanceof IOException ? "java.io.IOException" : "java.lang.IllegalArgumentException");
        StackTraceElement[] frames = failure.getStackTrace();
        for (int i = 0; i < Math.min(frames.length, 16); i++) {
            String symbol = frames[i].getClassName() + "." + frames[i].getMethodName();
            for (String allowed : DIAGNOSTIC_FRAMES) {
                if (allowed.equals(symbol)) {
                    output.println("\tat " + allowed + "(Unknown Source)");
                    return; // The first allowlisted frame, not necessarily frame zero.
                }
            }
        }
    }

    static void run(String[] args) throws IOException {
        ProgressEvents.reset();
        try { runInternal(args); } finally { ProgressEvents.reset(); }
    }

    private static void runInternal(String[] args) throws IOException {
        if (args.length > 0 && args[0].equals("file-facts")) {
            FileFacts.run(args);
            return;
        }
        if (args.length > 0 && args[0].equals("fingerprints")) {
            SourceFingerprints.run(args);
            return;
        }
        if (args.length == 0 || !args[0].equals("index")) throw new IllegalArgumentException(usage() + "\n" + SourceFingerprints.usage());
        ProgressEvents.reset();
        try {
        Path repo = null, output = null, ruleFile = null, classpathFile = null, metricsFile = null, proofFile = null, timingFile = null;
        String archiveCommit = null, archiveOrigin = null;
        Path checkpointOut = null, reuseInput = null, reuseFiles = null, progressFile = null, projectMetadata = null;
        boolean allMethods = false, discoverRoots = false, noConfigValues = false, frameworkInference = false;
        List<String> roots = new ArrayList<>(), sources = new ArrayList<>(), tests = new ArrayList<>(), configs = new ArrayList<>();
        Set<String> seen = new HashSet<>();
        for (int i = 1; i < args.length; i++) {
            String option = args[i];
            if (Set.of("--all-methods", "--discover-roots", "--no-config-values", "--framework-inference").contains(option)) {
                if (!seen.add(option)) throw new IllegalArgumentException("Duplicate option: " + option);
                switch (option) {
                    case "--all-methods" -> allMethods = true;
                    case "--discover-roots" -> discoverRoots = true;
                    case "--no-config-values" -> noConfigValues = true;
                    case "--framework-inference" -> frameworkInference = true;
                    default -> throw new IllegalArgumentException(usage());
                }
                continue;
            }
            if (!Set.of("--repo-root", "--scan-root", "--rules", "--out", "--source-root", "--test-root", "--config-file", "--classpath-file", "--metrics-out", "--classification-proof-out", "--timing-out", "--progress-out", "--checkpoint-out", "--reuse-checkpoint", "--reuse-files", "--archive-commit", "--archive-origin", "--project-metadata").contains(option) || i + 1 == args.length)
                throw new IllegalArgumentException(usage());
            String value = args[++i];
            if (!Set.of("--scan-root", "--source-root", "--test-root", "--config-file").contains(option) && !seen.add(option)) throw new IllegalArgumentException("Duplicate option: " + option);
            switch (option) {
                case "--repo-root" -> repo = Path.of(value);
                case "--scan-root" -> roots.add(value);
                case "--out" -> output = Path.of(value);
                case "--rules" -> ruleFile = Path.of(value);
                case "--source-root" -> sources.add(value);
                case "--test-root" -> tests.add(value);
                case "--config-file" -> configs.add(value);
                case "--classpath-file" -> classpathFile = Path.of(value);
                case "--metrics-out" -> metricsFile = Path.of(value);
                case "--classification-proof-out" -> proofFile = Path.of(value);
                case "--timing-out" -> timingFile = Path.of(value);
                case "--progress-out" -> progressFile = Path.of(value);
                case "--checkpoint-out" -> checkpointOut = Path.of(value);
                case "--reuse-checkpoint" -> reuseInput = Path.of(value);
                case "--reuse-files" -> reuseFiles = Path.of(value);
                case "--archive-commit" -> archiveCommit = value;
                case "--archive-origin" -> archiveOrigin = value;
                case "--project-metadata" -> projectMetadata = Path.of(value);
                default -> throw new IllegalArgumentException(usage());
            }
        }
        if (repo == null || output == null) throw new IllegalArgumentException(usage());
        if (noConfigValues && !configs.isEmpty())
            throw new IllegalArgumentException("--no-config-values forbids --config-file; resource configuration contents will not be read");
        repo = repo.toRealPath();
        Path workspace = Path.of(System.getProperty("traqen.workspace", System.getProperty("user.dir"))).toRealPath();
        if (discoverRoots) {
            ProjectRoots.Inputs discovered = ProjectRoots.discover(repo);
            roots.addAll(discovered.mainRoots());
            sources.addAll(discovered.mainRoots());
            tests.addAll(discovered.testRoots());
        }
        if (roots.isEmpty()) throw new IllegalArgumentException("At least one --scan-root or --discover-roots main Java root is required");
        if (allMethods && sources.isEmpty()) sources.addAll(roots);
        if (sources.isEmpty() && !configs.isEmpty())
            throw new IllegalArgumentException("--config-file requires --source-root");
        if (sources.isEmpty() && !tests.isEmpty())
            throw new IllegalArgumentException("--test-root requires --source-root");
        if (sources.isEmpty() && (classpathFile != null || metricsFile != null))
            throw new IllegalArgumentException("--classpath-file and --metrics-out require --source-root");
        List<Path> inputs = new ArrayList<>();
        if (ruleFile != null) inputs.add(ruleFile);
        if (classpathFile != null) inputs.add(classpathFile);
        if (projectMetadata != null) inputs.add(projectMetadata.toAbsolutePath().normalize());
        if ((reuseInput == null) != (reuseFiles == null)) throw new Failure(CHECKPOINT, "Reuse requires checkpoint and file list");
        if ((checkpointOut != null || reuseInput != null) && (!allMethods || sources.isEmpty()))
            throw new Failure(CHECKPOINT, "Checkpoint reuse requires all-methods source analysis");
        if (reuseInput != null) {
            reuseInput = checkpointInput(workspace, reuseInput);
            reuseFiles = checkpointInput(workspace, reuseFiles);
            inputs.add(reuseInput);
            inputs.add(reuseFiles);
        }
        output = validateOutput(repo, workspace, output, inputs, ruleFile);
        if (metricsFile != null) {
            metricsFile = validateOutput(repo, workspace, metricsFile, inputs, ruleFile);
            if (metricsFile.equals(output) || (Files.exists(output) && Files.exists(metricsFile) && Files.isSameFile(output, metricsFile)))
                throw new Failure(COLLISION, "Metrics output must differ from index output");
        }
        if (proofFile != null) {
            if (sources.isEmpty()) throw new IllegalArgumentException("--classification-proof-out requires --source-root");
            proofFile = validateOutput(repo, workspace, proofFile, inputs, ruleFile);
            for (Path other : new Path[]{output, metricsFile}) if (other != null && (proofFile.equals(other)
                    || Files.exists(proofFile) && Files.exists(other) && Files.isSameFile(proofFile, other)))
                throw new Failure(COLLISION, "Classification proof output must differ from other outputs");
        }
        if (timingFile != null) {
            timingFile = validateOutput(repo, workspace, timingFile, inputs, ruleFile);
            for (Path other : new Path[]{output, metricsFile, proofFile}) if (other != null && (timingFile.equals(other)
                    || Files.exists(timingFile) && Files.exists(other) && Files.isSameFile(timingFile, other)))
                throw new Failure(COLLISION, "Timing output must differ from other outputs");
            PhaseTimings.begin();
        }
        if (checkpointOut != null || reuseInput != null) {
            if(checkpointOut!=null) {
                checkpointOut=validateOutput(repo,workspace,checkpointOut,inputs,ruleFile);
                for(Path other:new Path[]{output,metricsFile,proofFile,timingFile})if(other!=null&&(other.equals(checkpointOut)||Files.exists(other)&&Files.exists(checkpointOut)&&Files.isSameFile(other,checkpointOut)))throw new Failure(COLLISION, "Checkpoint output must differ");
            }
            AnalysisReuse.begin(reuseInput,reuseFiles,checkpointOut);
        }
        if(progressFile!=null){progressFile=validateOutput(repo,workspace,progressFile,inputs,ruleFile);for(Path other:new Path[]{output,metricsFile,proofFile,timingFile,checkpointOut})if(other!=null&&(progressFile.equals(other)||Files.exists(progressFile)&&Files.exists(other)&&Files.isSameFile(progressFile,other)))throw new Failure(COLLISION, "Progress output must differ from other outputs");ProgressEvents.begin(progressFile,repo,sources.isEmpty()?roots:sources,tests);}
        long totalStart = PhaseTimings.now();
        List<Path> jars = classpathFile == null ? List.of() : ClasspathInput.read(classpathFile, workspace);
        String commit, remote;
        if (archiveCommit != null || archiveOrigin != null) {
            // A git archive has no .git metadata. Provenance is explicit, never borrowed
            // from its enclosing workspace repository or invented via git init.
            if (archiveCommit == null || !archiveCommit.matches("[0-9a-f]{40}") || archiveOrigin != null && archiveOrigin.isBlank())
                throw new IllegalArgumentException("Archive mode requires --archive-commit <complete SHA-1>; --archive-origin is optional but must be nonblank when supplied");
            if (!repo.startsWith(workspace) || Files.exists(repo.resolve(".git"), LinkOption.NOFOLLOW_LINKS))
                throw new IOException("Archive mode requires a workspace directory without its own .git");
            commit = archiveCommit;
            remote = archiveOrigin == null ? "本地仓库" : archiveOrigin;
        } else {
            String actualRoot = git(repo, "rev-parse", "--show-toplevel");
            if (!Path.of(actualRoot).toRealPath().equals(repo)) throw new IOException("repo-root must be the Git repository root");
            commit = git(repo, "rev-parse", "HEAD");
            if (!commit.matches("[0-9a-f]{40}")) throw new IOException("Expected a complete Git SHA-1 commit");
            boolean hasOrigin = git(repo, "remote").lines().anyMatch("origin"::equals);
            remote = hasOrigin ? git(repo, "remote", "get-url", "origin") : "本地仓库";
            if (remote.isBlank()) remote = "本地仓库";
        }
        XmlMapperDiagnostics.Metadata metadata = projectMetadata == null ? null
                : XmlMapperDiagnostics.read(projectMetadata, repo, workspace, commit);
        FrameworkRules rules = ruleFile == null ? FrameworkRules.none() : FrameworkRules.load(repo, ruleFile);
        if (sources.isEmpty() && !rules.jobRules().isEmpty())
            throw new IllegalArgumentException("Job entrypoint rules require --source-root for interface and method proof");
        long httpStart = PhaseTimings.now();
        Map<String,Object> document = JavaHttpAnalyzer.analyze(repo, roots, remote, commit, rules);
        PhaseTimings.add("http_scan_parse_routes_ms", httpStart);
        try (StagedOutput proofOutput = proofFile == null ? null : new StagedOutput(proofFile)) {
            Map<String, Object> metrics = null;
            if (!sources.isEmpty()) {
                CallChainAnalyzer.AnalysisResult result = CallChainAnalyzer.analyze(repo, sources, jars, document, rules, tests, configs,
                        allMethods, noConfigValues, frameworkInference);
                document = result.document();
                // Preserve eager proof serialization failures before enrichment/index output,
                // but retain only a temporary file, never a complete JSON string or byte array.
                if (proofOutput != null) {
                    ProgressEvents.stage("proof-serialization", "running");
                    proofOutput.write(IndexDocument.object("proofs", result.classificationProofs()));
                    ProgressEvents.stage("proof-serialization", "done");
                }
                var m = result.metrics();
                metrics = IndexDocument.object("totalCalls", m.totalCalls(), "resolvedCalls", m.resolvedCalls(),
                        "lombokAccessorCalls", m.lombokAccessorCalls(), "unresolvedCalls", m.unresolvedCalls());
            }
            XmlMapperDiagnostics.enrich(document, metadata);
            long serializationStart = PhaseTimings.now();
            ProgressEvents.stage("serialization", "running");
            writeAtomically(output, document);
            if (metricsFile != null) writeAtomically(metricsFile, metrics);
            if (proofOutput != null) proofOutput.replace();
            ProgressEvents.stage("serialization", "done");
            PhaseTimings.add("serialization_ms", serializationStart);
            PhaseTimings.add("analyzer_total_ms", totalStart);
            if (timingFile != null) writeAtomically(timingFile, PhaseTimings.finish());
            AnalysisReuse.finish();
            ProgressEvents.finish(document);
        }
        } finally { ProgressEvents.reset(); }
    }

    private static Path checkpointInput(Path workspace, Path value) throws IOException {
        Path input = WorkspacePaths.absolute(value, "Checkpoint");
        if (!input.startsWith(workspace)) throw new Failure(OUTSIDE, "Invalid analysis checkpoint input");
        Path current = workspace;
        for (Path part : workspace.relativize(input)) {
            current = current.resolve(part);
            if (Files.isSymbolicLink(current)) throw new Failure(LINK, "Checkpoint links forbidden");
        }
        if (!Files.isRegularFile(input, LinkOption.NOFOLLOW_LINKS) || Files.size(input) > 128L*1024*1024
                || !input.toRealPath().startsWith(workspace))
            throw new Failure(CHECKPOINT, "Invalid analysis checkpoint input");
        return input;
    }

    static Path validateOutput(Path repo, Path workspace, Path output, List<Path> inputs, Path ruleFile) throws IOException {
        output = WorkspacePaths.absolute(output, "Output");
        // Resolve existing parents before creating anything: symlinks must not turn a workspace path into an outside write.
        Path existing = output;
        while (existing != null && !Files.exists(existing, LinkOption.NOFOLLOW_LINKS)) existing = existing.getParent();
        if (!output.startsWith(workspace) || existing == null)
            throw new Failure(OUTSIDE, "Output must remain inside the workspace");
        Path checked = workspace;
        for (Path segment : workspace.relativize(output)) {
            checked = checked.resolve(segment);
            if (Files.isSymbolicLink(checked)) throw new Failure(LINK, "Output path must not contain symbolic links");
        }
        if (!existing.toRealPath().startsWith(workspace))
            throw new Failure(OUTSIDE, "Output must remain inside the workspace");
        // Never overwrite source or any file in the verification repository, including .git.
        if (output.startsWith(workspace.resolve("corpus"))) throw new Failure(CORPUS, "Output must not write into the read-only corpus");
        if (output.startsWith(repo) || output.getFileName().toString().toLowerCase(Locale.ROOT).endsWith(".java"))
            throw new Failure(SOURCE, "Output must not overwrite source or repository files");
        for (Path input : inputs) if (output.equals(WorkspacePaths.absolute(input, "Input"))
                || (Files.exists(output) && Files.isSameFile(output, input)))
            throw new Failure(INPUT, "Output must not overwrite the " + (input.equals(ruleFile) ? "rules input" : "classpath input"));
        return output;
    }

    static void writeAtomically(Path output, byte[] bytes) throws IOException {
        writeAtomically(output, stream -> stream.write(bytes));
    }

    static void writeAtomically(Path output, Map<String, Object> document) throws IOException {
        writeAtomically(output, stream -> IndexDocument.write(document, stream));
    }

    @FunctionalInterface
    interface OutputWriter { void write(OutputStream output) throws IOException; }

    static void writeAtomically(Path output, OutputWriter writer) throws IOException {
        try (StagedOutput staged = new StagedOutput(output)) {
            staged.write(writer);
            staged.replace();
        }
    }

    /** One scoped temporary output: serialization and replacement can be ordered separately. */
    static final class StagedOutput implements AutoCloseable {
        private final Path output;
        private Path temporary;
        private boolean ready;

        StagedOutput(Path output) { this.output = output; }

        void write(Map<String, Object> document) throws IOException {
            write(stream -> IndexDocument.write(document, stream));
        }

        void write(OutputWriter writer) throws IOException {
            if (temporary != null) throw new IllegalStateException("Output already staged");
            Files.createDirectories(output.getParent());
            temporary = Files.createTempFile(output.getParent(), ".traqen-", ".json");
            try (OutputStream stream = Files.newOutputStream(temporary)) {
                writer.write(stream);
            }
            ready = true;
        }

        void replace() throws IOException {
            if (!ready) throw new IllegalStateException("Output has not been successfully staged");
            // Replace the directory entry, not the existing inode (which could be a hard link to source).
            try { AtomicOutput.replace(temporary, output); }
            catch (AtomicMoveNotSupportedException e) { Files.move(temporary, output, StandardCopyOption.REPLACE_EXISTING); }
            ready = false;
        }

        @Override public void close() throws IOException {
            if (temporary != null) Files.deleteIfExists(temporary);
        }
    }

    private static String git(Path repo, String... command) throws IOException {
        List<String> args = new ArrayList<>(List.of("git", "-C", repo.toString(), "-c", "core.fsmonitor=false"));
        args.addAll(List.of(command));
        ProcessBuilder builder = new ProcessBuilder(args).redirectErrorStream(true);
        Map<String, String> env = builder.environment();
        env.keySet().removeIf(k -> k.startsWith("GIT_"));
        env.put("GIT_CONFIG_GLOBAL", "/dev/null"); env.put("GIT_CONFIG_SYSTEM", "/dev/null");
        env.put("GIT_OPTIONAL_LOCKS", "0"); env.put("GIT_TERMINAL_PROMPT", "0");
        Process process = builder.start();
        String result = new String(process.getInputStream().readAllBytes(), StandardCharsets.UTF_8).strip();
        try {
            if (process.waitFor() != 0) throw new IOException("Cannot read required repository Git metadata: " + String.join(" ", command));
        } catch (InterruptedException e) {
            Thread.currentThread().interrupt(); throw new IOException("Interrupted while reading Git metadata", e);
        }
        return result;
    }
    private static String usage() {
        return "index --repo-root <dir> --scan-root <relative src/main/java directory> [--scan-root ...] [--rules <json>] [--source-root <relative src/main/java directory> ...] [--test-root <relative src/test/java directory> ...] [--config-file <relative YAML/properties file> ...] [--classpath-file <file>] [--metrics-out <file>] [--classification-proof-out <file>] [--all-methods] [--discover-roots] [--no-config-values] [--framework-inference] [--archive-commit <SHA-1> [--archive-origin <url>]] --out <file>";
    }
}
