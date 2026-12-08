package io.traqen.javaindex;

import com.fasterxml.jackson.databind.DeserializationFeature;
import com.fasterxml.jackson.databind.JsonNode;
import com.fasterxml.jackson.databind.ObjectMapper;
import com.github.javaparser.JavaParser;
import com.github.javaparser.ParseResult;
import com.github.javaparser.ParserConfiguration;
import com.github.javaparser.ast.CompilationUnit;
import com.github.javaparser.ast.Node;
import com.github.javaparser.ast.body.BodyDeclaration;
import com.github.javaparser.ast.body.MethodDeclaration;
import com.github.javaparser.ast.body.TypeDeclaration;
import com.github.javaparser.ast.expr.ObjectCreationExpr;
import com.github.javaparser.printer.PrettyPrinter;
import com.github.javaparser.printer.configuration.Indentation;
import com.github.javaparser.printer.configuration.PrettyPrinterConfiguration;
import java.io.IOException;
import java.nio.charset.StandardCharsets;
import java.nio.file.*;
import java.security.MessageDigest;
import java.security.NoSuchAlgorithmException;
import java.util.*;
import static io.traqen.javaindex.IndexDocument.object;

/** Source-only bridge for document bindings. No Git, symbol solver, or corpus execution. */
final class SourceFingerprints {
    private static final ObjectMapper JSON = new ObjectMapper().enable(DeserializationFeature.FAIL_ON_TRAILING_TOKENS);
    private SourceFingerprints() { }

    static void run(String[] args) throws IOException {
        Path repo = null, filesFile = null, output = null;
        Set<String> seen = new HashSet<>();
        for (int i = 1; i < args.length; i++) {
            String option = args[i];
            if (!Set.of("--repo-root", "--files-file", "--out").contains(option) || i + 1 == args.length)
                throw new IllegalArgumentException(usage());
            if (!seen.add(option)) throw new IllegalArgumentException("Duplicate option: " + option);
            Path value = Path.of(args[++i]);
            switch (option) {
                case "--repo-root" -> repo = value;
                case "--files-file" -> filesFile = value;
                case "--out" -> output = value;
                default -> throw new IllegalArgumentException(usage());
            }
        }
        if (repo == null || filesFile == null || output == null) throw new IllegalArgumentException(usage());
        Path workspace = Path.of(System.getProperty("traqen.workspace", System.getProperty("user.dir"))).toRealPath();
        repo = repo.toAbsolutePath().normalize();
        if (!repo.startsWith(workspace)) throw new IOException("repo-root must remain inside the workspace");
        rejectSymlinks(repo.getRoot(), repo, "Repository");
        repo = repo.toRealPath();
        if (!repo.startsWith(workspace) || !Files.isDirectory(repo, LinkOption.NOFOLLOW_LINKS))
            throw new IOException("repo-root must be an ordinary workspace directory");
        filesFile = filesFile.toAbsolutePath().normalize();
        if (!filesFile.startsWith(workspace)) throw new IOException("Files input must remain inside the workspace");
        rejectSymlinks(filesFile.getRoot(), filesFile, "Files input");
        if (!Files.isRegularFile(filesFile, LinkOption.NOFOLLOW_LINKS))
            throw new IOException("Files input must be an ordinary JSON file");
        SortedMap<String, Path> files = readFiles(repo, filesFile);
        List<Path> inputs = new ArrayList<>(files.values());
        inputs.add(filesFile);
        output = validateOutput(repo, workspace, output, inputs);
        byte[] bytes = IndexDocument.bytes(analyze(files));
        writeAtomically(output, bytes);
    }

    private static SortedMap<String, Path> readFiles(Path repo, Path filesFile) throws IOException {
        JsonNode values = JSON.readTree(Files.readString(filesFile, StandardCharsets.UTF_8));
        if (values == null || !values.isArray()) throw new IOException("Files input must be a JSON array of relative Java filenames");
        SortedMap<String, Path> files = new TreeMap<>();
        for (JsonNode value : values) {
            if (!value.isTextual()) throw new IOException("Files input must contain only filename strings");
            String name = value.textValue();
            Path relative = Path.of(name);
            // Accept only canonical, platform-independent evidence paths. Never normalize away traversal.
            if (relative.isAbsolute() || name.indexOf('\\') >= 0 || name.matches("^[A-Za-z]:.*")
                    || !name.matches("(?:[^/]+/)*src/main/java/.+\\.java"))
                throw new IOException("Java file must be repository-relative and within src/main/java: " + name);
            for (String part : name.split("/", -1))
                if (Set.of("", ".", "..", ".git", "target").contains(part))
                    throw new IOException("Java filename contains a forbidden path segment: " + name);
            Path source = repo.resolve(relative);
            rejectSymlinks(repo, source, "Java source");
            if (!source.startsWith(repo) || !Files.isRegularFile(source, LinkOption.NOFOLLOW_LINKS))
                throw new IOException("Java source must be an existing ordinary file: " + name);
            if (files.putIfAbsent(name, source) != null) throw new IOException("Duplicate Java filename: " + name);
        }
        return files;
    }

    private static Map<String, Object> analyze(SortedMap<String, Path> files) throws IOException {
        JavaParser parser = new JavaParser(new ParserConfiguration()
                .setLanguageLevel(ParserConfiguration.LanguageLevel.JAVA_21).setCharacterEncoding(StandardCharsets.UTF_8));
        List<Map<String, Object>> result = new ArrayList<>();
        for (var file : files.entrySet()) {
            ParseResult<CompilationUnit> parsed = parser.parse(Files.readString(file.getValue(), StandardCharsets.UTF_8));
            if (!parsed.isSuccessful() || parsed.getResult().isEmpty())
                throw new IOException("Cannot parse Java source: " + file.getKey());
            CompilationUnit unit = parsed.getResult().orElseThrow();
            List<Map<String, Object>> methods = new ArrayList<>(), types = new ArrayList<>();
            String pkg = unit.getPackageDeclaration().map(p -> p.getNameAsString() + ".").orElse("");
            for (TypeDeclaration<?> type : unit.getTypes()) collect(type, pkg + type.getNameAsString(), methods, types);
            methods.sort(Comparator.comparing((Map<String, Object> m) -> (String) m.get("className"))
                    .thenComparing(m -> (String) m.get("methodName"))
                    .thenComparingInt(m -> (Integer) m.get("startLine"))
                    .thenComparingInt(m -> (Integer) m.get("endLine"))
                    .thenComparing(m -> (String) m.get("sha256")));
            types.sort(Comparator.comparing((Map<String, Object> t) -> (String) t.get("className"))
                    .thenComparingInt(t -> (Integer) t.get("startLine"))
                    .thenComparingInt(t -> (Integer) t.get("endLine"))
                    .thenComparing(t -> (String) t.get("sha256")));
            result.add(object("file", file.getKey(), "methods", methods, "types", types));
        }
        return object("files", result);
    }

    static void collect(TypeDeclaration<?> type, String name, List<Map<String, Object>> methods,
                                List<Map<String, Object>> types) {
        types.add(object("className", name, "startLine", type.getBegin().orElseThrow().line,
                "endLine", type.getEnd().orElseThrow().line, "sha256", hash(type)));
        // Local named classes and enum-constant bodies remain in enclosing hashes only.
        // Anonymous declarations have the same source-only identity as the graph index.
        for (BodyDeclaration<?> member : type.getMembers()) {
            if (member instanceof MethodDeclaration method) collectMethod(method, name, type, methods);
            else if (member instanceof TypeDeclaration<?> nested)
                collect(nested, name + "." + nested.getNameAsString(), methods, types);
        }
    }

    private static void collectMethod(MethodDeclaration method, String owner, TypeDeclaration<?> lexicalType,
                                      List<Map<String, Object>> methods) {
        methods.add(object("className", owner, "methodName", method.getNameAsString(),
                "startLine", method.getBegin().orElseThrow().line, "endLine", method.getEnd().orElseThrow().line,
                "parameterTypes", AnonymousIdentity.parameterTypes(method), "sha256", hash(method)));
        List<ObjectCreationExpr> creations = method.findAll(ObjectCreationExpr.class).stream()
                .filter(c -> c.getAnonymousClassBody().isPresent())
                .filter(c -> c.findAncestor(MethodDeclaration.class).orElse(null) == method)
                .filter(c -> c.findAncestor(TypeDeclaration.class).orElse(null) == lexicalType)
                .sorted(Comparator.comparingInt((ObjectCreationExpr c) -> c.getBegin().orElseThrow().line)
                        .thenComparingInt(c -> c.getBegin().orElseThrow().column)).toList();
        int ordinal = 0;
        ObjectCreationExpr enclosing = AnonymousIdentity.enclosingAnonymous(method);
        for (ObjectCreationExpr creation : creations) {
            if (AnonymousIdentity.enclosingAnonymous(creation) != enclosing) continue;
            String anonymous = AnonymousIdentity.owner(owner, method, ++ordinal);
            for (BodyDeclaration<?> member : creation.getAnonymousClassBody().orElseThrow())
                if (member instanceof MethodDeclaration callback) collectMethod(callback, anonymous, lexicalType, methods);
        }
    }

    /** The source ranges above are evidence only, never input to the SHA-256 digest. */
    static String hash(Node original) {
        Node copy = original.clone();
        List<Node> nodes = new ArrayList<>();
        copy.walk(nodes::add);
        for (Node node : nodes) {
            node.removeComment();
            for (var comment : new ArrayList<>(node.getOrphanComments())) node.removeOrphanComment(comment);
        }
        PrettyPrinterConfiguration configuration = new PrettyPrinterConfiguration()
                .setIndentType(Indentation.IndentType.SPACES).setIndentSize(4).setTabWidth(4)
                .setEndOfLineCharacter("\n").setPrintComments(false).setPrintJavadoc(false)
                .setSpaceAroundOperators(true).setColumnAlignParameters(false).setColumnAlignFirstMethodChain(false)
                .setIndentCaseInSwitch(true).setOrderImports(false).setMaxEnumConstantsToAlignHorizontally(5);
        String normalized = new PrettyPrinter(configuration).print(copy)
                .replace("\r\n", "\n").replace('\r', '\n').stripTrailing() + "\n";
        try {
            return HexFormat.of().formatHex(MessageDigest.getInstance("SHA-256").digest(normalized.getBytes(StandardCharsets.UTF_8)));
        } catch (NoSuchAlgorithmException e) {
            throw new IllegalStateException("SHA-256 is required by the Java runtime", e);
        }
    }

    private static Path validateOutput(Path repo, Path workspace, Path output, List<Path> inputs) throws IOException {
        output = output.toAbsolutePath().normalize();
        Path existing = output;
        while (existing != null && !Files.exists(existing, LinkOption.NOFOLLOW_LINKS)) existing = existing.getParent();
        if (!output.startsWith(workspace) || existing == null || !existing.toRealPath().startsWith(workspace))
            throw new IOException("Output must remain inside the workspace");
        rejectSymlinks(workspace, output, "Output");
        if (output.startsWith(workspace.resolve("corpus")))
            throw new IOException("Output must not write into the read-only corpus");
        if (output.startsWith(repo) || output.getFileName().toString().endsWith(".java"))
            throw new IOException("Output must not overwrite source or repository files");
        for (Path input : inputs)
            if (output.equals(input) || (Files.exists(output) && Files.isSameFile(output, input)))
                throw new IOException("Output must not overwrite fingerprint inputs");
        if (Files.isDirectory(output, LinkOption.NOFOLLOW_LINKS)) throw new IOException("Output must be a JSON file, not a directory");
        return output;
    }

    private static void rejectSymlinks(Path root, Path path, String label) throws IOException {
        Path at = root;
        for (Path segment : root.relativize(path)) {
            at = at.resolve(segment);
            if (Files.isSymbolicLink(at)) throw new IOException(label + " path must not contain symbolic links");
        }
    }

    private static void writeAtomically(Path output, byte[] bytes) throws IOException {
        Files.createDirectories(output.getParent());
        Path temporary = Files.createTempFile(output.getParent(), ".traqen-fingerprints-", ".json");
        try {
            Files.write(temporary, bytes);
            // Do not silently downgrade to a non-atomic replacement on an unsupported filesystem.
            Files.move(temporary, output, StandardCopyOption.ATOMIC_MOVE, StandardCopyOption.REPLACE_EXISTING);
        } finally { Files.deleteIfExists(temporary); }
    }

    static String usage() {
        return "fingerprints --repo-root <dir> --files-file <JSON array of relative Java filenames> --out <file>";
    }
}
