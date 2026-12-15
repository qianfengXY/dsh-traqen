package io.traqen.javaindex;

import com.fasterxml.jackson.core.JsonParser;
import com.fasterxml.jackson.databind.*;
import java.io.IOException;
import java.nio.charset.StandardCharsets;
import java.nio.file.*;
import java.nio.file.attribute.BasicFileAttributes;
import java.security.*;
import java.util.*;
import static io.traqen.javaindex.IndexDocument.object;

/** Consumes counts ONLY, never opens XML/SQL. The Java-only input fingerprint is mandatory. */
final class XmlMapperDiagnostics {
    private static final ObjectMapper JSON = new ObjectMapper().enable(JsonParser.Feature.STRICT_DUPLICATE_DETECTION);
    private static final Set<String> ROOT_KEYS = Set.of("version", "sourceCommit", "javaManifestSha256", "mapperFileCount", "statementCount", "mappers");
    private static final String JAVA = "(?:^|.*/)src/(?:main|test)/java/.+\\.java$";
    private static final String IDENT = "[A-Za-z_$][A-Za-z0-9_$]*";
    record Statement(String id, String kind) { }
    record Mapper(String file, String sha256, String namespace, List<Statement> statements) { }
    record Metadata(int fileCount, int statementCount, List<Mapper> mappers) { }
    private XmlMapperDiagnostics() { }

    static Metadata read(Path path, Path snapshot, Path workspace, String commit) throws IOException {
        try {
            Path file = WorkspacePaths.absolute(path, "Metadata"), allowed = workspace.toRealPath(), root = snapshot.toRealPath();
            if (!file.startsWith(allowed) || file.startsWith(root)) throw invalid();
            Path current = allowed;
            for (Path part : allowed.relativize(file)) {
                current = current.resolve(part);
                if (Files.isSymbolicLink(current)) throw invalid();
            }
            var before = Files.readAttributes(file, BasicFileAttributes.class, LinkOption.NOFOLLOW_LINKS);
            if (!before.isRegularFile() || before.size() > 2 * 1024 * 1024 || !file.toRealPath().startsWith(allowed)) throw invalid();
            try { if (((Number) Files.getAttribute(file, "unix:nlink", LinkOption.NOFOLLOW_LINKS)).intValue() != 1) throw invalid(); }
            catch (UnsupportedOperationException ignored) { /* Windows caller additionally uses assertPrivateFile. */ }
            byte[] raw = Files.readAllBytes(file);
            var after = Files.readAttributes(file, BasicFileAttributes.class, LinkOption.NOFOLLOW_LINKS);
            if (raw.length > 2 * 1024 * 1024 || before.size() != after.size() || !Objects.equals(before.fileKey(), after.fileKey())
                    || !before.lastModifiedTime().equals(after.lastModifiedTime())) throw invalid();
            JsonNode data = JSON.readTree(raw);
            keys(data, ROOT_KEYS);
            if (integer(data, "version", 1) != 1 || !text(data, "sourceCommit", "[0-9a-f]{40}", 40).equals(commit)
                    || !text(data, "javaManifestSha256", "[0-9a-f]{64}", 64).equals(javaManifest(root))) throw invalid();
            int files = integer(data, "mapperFileCount", 10000), statements = integer(data, "statementCount", 100000);
            if (!data.path("mappers").isArray() || data.path("mappers").size() != files) throw invalid();
            List<Mapper> mappers = new ArrayList<>();
            Set<String> seenFiles = new HashSet<>();
            int total = 0;
            for (JsonNode mapper : data.path("mappers")) {
                keys(mapper, Set.of("file", "sha256", "namespace", "statements"));
                String name = mapper.path("file").asText("");
                if (name.isBlank() || name.length() > 4096 || name.startsWith("/") || name.contains("\\") || name.contains(":")
                        || name.indexOf('\0') >= 0 || Arrays.stream(name.split("/", -1)).anyMatch(p -> p.isEmpty() || p.equals(".") || p.equals("..") || p.equals(".git"))
                        || !name.toLowerCase(Locale.ROOT).endsWith(".xml") || !seenFiles.add(name)) throw invalid();
                String sha = text(mapper, "sha256", "[0-9a-f]{64}", 64);
                String namespace = text(mapper, "namespace", IDENT + "(?:\\." + IDENT + ")*", 512);
                if (!mapper.path("statements").isArray() || mapper.path("statements").size() > 100000) throw invalid();
                List<Statement> methods = new ArrayList<>();
                // Counts preserve legal databaseId variants; their discriminator is deliberately not exported.
                for (JsonNode statement : mapper.path("statements")) {
                    keys(statement, Set.of("id", "kind"));
                    String id = text(statement, "id", IDENT, 256);
                    String kind = text(statement, "kind", "select|insert|update|delete", 6);
                    methods.add(new Statement(id, kind));
                    if (++total > 100000) throw invalid();
                }
                mappers.add(new Mapper(name, sha, namespace, List.copyOf(methods)));
            }
            if (statements != total) throw invalid();
            return new Metadata(files, statements, List.copyOf(mappers));
        } catch (IOException | RuntimeException failure) {
            // Jackson messages can contain JSON values; do not propagate them or any cause.
            throw invalid();
        }
    }

    static String javaManifest(Path root) throws IOException {
        try {
            List<Path> files;
            try (var entries = Files.walk(root)) {
                files = entries.filter(p -> !p.equals(root)).toList();
            }
            List<Path> java = new ArrayList<>();
            for (Path file : files) {
                if (Files.isSymbolicLink(file)) throw invalid();
                String name = relative(root, file);
                if (name.matches(JAVA) && !Arrays.asList(name.split("/")).contains(".git")
                        && Files.isRegularFile(file, LinkOption.NOFOLLOW_LINKS)) java.add(file);
            }
            if (java.size() > 200000) throw invalid();
            java.sort((a, b) -> Arrays.compareUnsigned(relative(root, a).getBytes(StandardCharsets.UTF_8), relative(root, b).getBytes(StandardCharsets.UTF_8)));
            MessageDigest manifest = MessageDigest.getInstance("SHA-256");
            long total = 0;
            for (Path file : java) {
                long size = Files.size(file);
                total += size;
                if (size > 64L * 1024 * 1024 || total > 1024L * 1024 * 1024) throw invalid();
                byte[] bytes = Files.readAllBytes(file);
                if (bytes.length != size) throw invalid();
                String hash = HexFormat.of().formatHex(MessageDigest.getInstance("SHA-256").digest(bytes));
                manifest.update((relative(root, file) + "\0" + hash + "\n").getBytes(StandardCharsets.UTF_8));
            }
            return HexFormat.of().formatHex(manifest.digest());
        } catch (NoSuchAlgorithmException failure) { throw new IllegalStateException("Required SHA-256 unavailable"); }
    }
    private static String relative(Path root, Path file) { return root.relativize(file).toString().replace('\\', '/'); }
    private static IOException invalid() { return new IOException("Invalid project metadata; XML/SQL content was not read by the analyzer"); }
    private static void keys(JsonNode value, Set<String> expected) throws IOException {
        if (value == null || !value.isObject()) throw invalid();
        Set<String> actual = new HashSet<>();
        value.fieldNames().forEachRemaining(actual::add);
        if (!actual.equals(expected)) throw invalid();
    }
    private static int integer(JsonNode value, String key, int maximum) throws IOException {
        JsonNode n = value.path(key);
        if (!n.isIntegralNumber() || !n.canConvertToInt() || n.intValue() < 0 || n.intValue() > maximum) throw invalid();
        return n.intValue();
    }
    private static String text(JsonNode value, String key, String regex, int limit) throws IOException {
        JsonNode n = value.path(key);
        if (!n.isTextual() || n.textValue().length() > limit || !n.textValue().matches(regex)) throw invalid();
        return n.textValue();
    }

    static void enrich(Map<String, Object> document, Metadata input) {
        if (input == null || input.fileCount() == 0) return;
        Map<String, List<Map<String, Object>>> methods = new TreeMap<>();
        Set<String> tables = new HashSet<>(), related = new HashSet<>();
        for (var node : StaticSourceFacts.maps(document.get("nodes"))) {
            if ("table".equals(node.get("kind"))) tables.add(String.valueOf(node.get("id")));
            if ("method".equals(node.get("symbolKind"))) {
                String key = node.get("className") + "#" + node.get("methodName");
                methods.computeIfAbsent(key, k -> new ArrayList<>()).add(node);
            }
        }
        for (var edge : StaticSourceFacts.maps(document.get("edges"))) if ("accesses".equals(edge.get("kind")) && tables.contains(edge.get("to"))) related.add(String.valueOf(edge.get("from")));
        Map<String, Object> first = null;
        int missing = 0;
        for (Mapper mapper : input.mappers()) for (Statement statement : mapper.statements()) {
            List<Map<String, Object>> candidates = methods.getOrDefault(mapper.namespace() + "#" + statement.id(), List.of());
            for (var method : candidates) {
                var fact = StaticSourceFacts.map(method.get("dataOperation"));
                if (related.contains(String.valueOf(method.get("id"))) || tables.contains(fact.get("table"))) continue;
                if (StaticSourceFacts.map(method.get("evidence")).isEmpty()) continue;
                missing++;
                if (first == null || IndexDocument.evidenceKey(StaticSourceFacts.map(method.get("evidence")))
                        .compareTo(IndexDocument.evidenceKey(StaticSourceFacts.map(first.get("evidence")))) < 0) first = method;
            }
        }
        if (first != null) ProjectBoundaryDiagnostics.add(document, List.of(object("code", ProjectBoundaryDiagnostics.XML_SQL,
                "message", ProjectBoundaryDiagnostics.XML_MESSAGE + " XML 文件 " + input.fileCount() + " 个，SQL 语句 "
                        + input.statementCount() + " 个；" + missing + " 个对应源码方法未建立表关系（仅计数，不解析 SQL）。",
                "evidence", new LinkedHashMap<>(StaticSourceFacts.map(first.get("evidence"))))));
    }
}
