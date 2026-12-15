package io.traqen.javaindex;

import java.io.BufferedReader;
import java.io.IOException;
import java.io.StringReader;
import java.nio.channels.Channels;
import java.nio.channels.SeekableByteChannel;
import java.nio.charset.StandardCharsets;
import java.nio.file.*;
import java.util.*;
import org.yaml.snakeyaml.LoaderOptions;
import org.yaml.snakeyaml.Yaml;
import org.yaml.snakeyaml.constructor.SafeConstructor;
import org.yaml.snakeyaml.nodes.*;

/** Explicit, read-only configuration authorization. Only key locations survive parsing. */
final class ConfigFiles {
    private static final String INPUT_ERROR = "Config files must be ordinary repository-relative YAML or properties files";
    private static final String PARSE_ERROR = "Configuration file could not be parsed safely; no definitions were retained";
    private static final int MAX_CHARACTERS = 3_000_000;
    private static final int MAX_DEPTH = 50;

    private record Definition(String canonicalKey, String file, int startLine, int endLine) { }
    private record Input(String file, Path path) { }
    private static final Comparator<Definition> ORDER = Comparator.comparing(Definition::file)
            .thenComparingInt(Definition::startLine).thenComparingInt(Definition::endLine)
            .thenComparing(Definition::canonicalKey);

    private final List<String> files;
    private final List<Definition> definitions;
    private final List<Map<String, Object>> diagnostics;

    private ConfigFiles(List<String> files, List<Definition> definitions, List<Map<String, Object>> diagnostics) {
        this.files = List.copyOf(files);
        this.definitions = definitions.stream().distinct().sorted(ORDER).toList();
        this.diagnostics = List.copyOf(diagnostics);
    }

    static ConfigFiles read(Path repoRoot, List<String> supplied) throws IOException {
        if (supplied == null) throw new IOException(INPUT_ERROR);
        // No authorization means no filesystem access, including directory discovery.
        if (supplied.isEmpty()) return new ConfigFiles(List.of(), List.of(), List.of());
        List<Input> inputs;
        try {
            Path workspace = Path.of(System.getProperty("traqen.workspace", System.getProperty("user.dir")))
                    .toAbsolutePath().normalize();
            Path root = repoRoot.toAbsolutePath().normalize();
            rejectSymlinks(workspace);
            rejectSymlinks(root);
            workspace = WorkspacePaths.absolute(workspace, "Workspace");
            root = WorkspacePaths.absolute(root, "Repository");
            if (!Files.isDirectory(workspace, LinkOption.NOFOLLOW_LINKS)
                    || !Files.isDirectory(root, LinkOption.NOFOLLOW_LINKS)
                    || !root.startsWith(workspace) || !root.toRealPath().startsWith(workspace.toRealPath()))
                throw new IOException(INPUT_ERROR);
            SortedMap<String, Path> paths = new TreeMap<>();
            // Validate the complete authorization list before opening any input.
            for (String value : supplied) {
                if (value == null || value.isBlank() || value.contains("\\") || value.contains(":"))
                    throw new IOException(INPUT_ERROR);
                Path relative = Path.of(value);
                if (relative.isAbsolute()) throw new IOException(INPUT_ERROR);
                for (Path part : relative) if (part.toString().equals("..")) throw new IOException(INPUT_ERROR);
                Path path = root.resolve(relative).normalize();
                String name = root.relativize(path).toString().replace('\\', '/');
                if (!path.startsWith(root) || !(name.endsWith(".yaml") || name.endsWith(".yml") || name.endsWith(".properties")))
                    throw new IOException(INPUT_ERROR);
                rejectSymlinks(path);
                if (!Files.isRegularFile(path, LinkOption.NOFOLLOW_LINKS) || !path.toRealPath().startsWith(root))
                    throw new IOException(INPUT_ERROR);
                paths.put(name, path);
            }
            inputs = paths.entrySet().stream().map(entry -> new Input(entry.getKey(), entry.getValue())).toList();
        } catch (IOException | RuntimeException rejected) {
            // Neither user-supplied strings, host paths nor filesystem exception text escape.
            throw new IOException(INPUT_ERROR);
        }
        List<Definition> keys = new ArrayList<>();
        List<Map<String, Object>> problems = new ArrayList<>();
        for (Input input : inputs) {
            String text;
            try (SeekableByteChannel channel = Files.newByteChannel(input.path,
                    Set.of(StandardOpenOption.READ, LinkOption.NOFOLLOW_LINKS));
                 var reader = Channels.newReader(channel, StandardCharsets.UTF_8.newDecoder(), -1)) {
                StringBuilder buffer = new StringBuilder();
                char[] block = new char[4096];
                int count;
                while ((count = reader.read(block)) != -1) {
                    if (buffer.length() + count > MAX_CHARACTERS) throw new ParseFailure();
                    buffer.append(block, 0, count);
                }
                text = buffer.toString();
            } catch (ParseFailure | java.nio.charset.CharacterCodingException malformed) {
                problems.add(problem(input.file));
                continue;
            } catch (IOException | RuntimeException unreadable) {
                throw new IOException(INPUT_ERROR);
            }
            List<Definition> parsed = new ArrayList<>();
            try {
                if (input.file.endsWith(".properties")) properties(text, input.file, parsed);
                else yaml(text, input.file, parsed);
                keys.addAll(parsed);
            } catch (IOException | RuntimeException malformed) {
                // Never use a parser message, mark snippet, exception cause, or scalar value.
                problems.add(problem(input.file));
            }
        }
        return new ConfigFiles(inputs.stream().map(Input::file).toList(), keys, problems);
    }

    List<String> files() { return files; }

    /** Evidence only; callers keep the requested key spelling on the configuration node. */
    List<Map<String, Object>> definitions(String key, boolean dynamic) {
        String wanted = canonical(key);
        if (wanted.isEmpty()) return List.of();
        SortedMap<String, Map<String, Object>> found = new TreeMap<>();
        for (Definition definition : definitions) {
            String actual = definition.canonicalKey;
            if (actual.equals(wanted) || dynamic && (actual.startsWith(wanted + ".") || actual.startsWith(wanted + "["))) {
                Map<String, Object> evidence = evidence(definition.file, definition.startLine, definition.endLine);
                found.put(IndexDocument.evidenceKey(evidence), evidence);
            }
        }
        return List.copyOf(found.values());
    }

    List<Map<String, Object>> diagnostics() { return diagnostics; }

    /** Spring-style relaxed spelling within segments; dots and list boundaries stay significant. */
    static String canonical(String key) {
        return key == null ? "" : key.replace("-", "").replace("_", "").toLowerCase(Locale.ROOT);
    }

    private static void yaml(String text, String file, List<Definition> keys) throws ParseFailure {
        LoaderOptions options = new LoaderOptions();
        options.setCodePointLimit(MAX_CHARACTERS);
        options.setNestingDepthLimit(MAX_DEPTH);
        options.setMaxAliasesForCollections(0);
        // Compose nodes only. Default tag inspection rejects Java tags; local !include tags stay inert.
        Yaml parser = new Yaml(new SafeConstructor(options));
        for (Node document : parser.composeAll(new StringReader(text))) {
            if (document == null) continue;
            if (document instanceof ScalarNode scalar) {
                if (scalar.getValue().isEmpty()) continue; // An empty document has no definitions.
                throw new ParseFailure();
            }
            Set<Node> visited = Collections.newSetFromMap(new IdentityHashMap<>());
            yamlNode(document, "", file, keys, visited, 0);
        }
    }

    private static void yamlNode(Node node, String prefix, String file, List<Definition> keys,
                                 Set<Node> visited, int depth) throws ParseFailure {
        if (depth > MAX_DEPTH || !visited.add(node)) throw new ParseFailure();
        if (node instanceof MappingNode mapping) {
            for (NodeTuple tuple : mapping.getValue()) {
                if (!(tuple.getKeyNode() instanceof ScalarNode scalar) || !visited.add(scalar)
                        || Tag.MERGE.equals(scalar.getTag())) throw new ParseFailure();
                String name = scalar.getValue();
                if (name.isEmpty()) throw new ParseFailure();
                String path = prefix.isEmpty() ? name : prefix + "." + name;
                int start = scalar.getStartMark().getLine() + 1;
                int end = scalar.getEndMark().getLine() + 1;
                // End marks are exclusive; a mark in column zero belongs to the previous line.
                if (scalar.getEndMark().getColumn() == 0 && end > start) end--;
                add(keys, path, file, start, end);
                yamlNode(tuple.getValueNode(), path, file, keys, visited, depth + 1);
            }
        } else if (node instanceof SequenceNode sequence) {
            for (int i = 0; i < sequence.getValue().size(); i++) {
                Node item = sequence.getValue().get(i);
                String path = prefix + "[" + i + "]";
                // Scalar list members have no key token: their definition evidence is the item line only.
                int line = item.getStartMark().getLine() + 1;
                add(keys, path, file, line, line);
                yamlNode(item, path, file, keys, visited, depth + 1);
            }
        } else if (!(node instanceof ScalarNode)) {
            throw new ParseFailure();
        }
        // Scalar value text is deliberately never inspected here.
    }

    private static void properties(String text, String file, List<Definition> keys) throws IOException {
        try (BufferedReader reader = new BufferedReader(new StringReader(text))) {
            String line;
            int lineNumber = 0;
            while ((line = reader.readLine()) != null) {
                lineNumber++;
                int from = whitespaceEnd(line);
                if (from == line.length() || line.charAt(from) == '#' || line.charAt(from) == '!') continue;
                int startLine = lineNumber, endLine = lineNumber;
                StringBuilder rawKey = new StringBuilder();
                boolean keyFinished = false, escaped = false;
                while (true) {
                    int slashes = 0;
                    for (int i = line.length() - 1; i >= 0 && line.charAt(i) == '\\'; i--) slashes++;
                    boolean continued = slashes % 2 == 1;
                    int end = line.length() - (continued ? 1 : 0);
                    // Read only the key. Values are skipped, including all their continuation lines.
                    for (int i = from; i < end && !keyFinished; i++) {
                        char ch = line.charAt(i);
                        if (!escaped && (whitespace(ch) || ch == '=' || ch == ':')) {
                            keyFinished = true;
                        } else {
                            rawKey.append(ch);
                            endLine = lineNumber;
                            escaped = !escaped && ch == '\\';
                        }
                    }
                    if (!continued || (line = reader.readLine()) == null) break;
                    lineNumber++;
                    from = whitespaceEnd(line);
                }
                add(keys, unescapeKey(rawKey.toString()), file, startLine, endLine);
            }
        }
    }

    private static String unescapeKey(String key) throws ParseFailure {
        StringBuilder result = new StringBuilder();
        for (int i = 0; i < key.length(); i++) {
            char ch = key.charAt(i);
            if (ch != '\\') {
                result.append(ch);
                continue;
            }
            if (++i == key.length()) throw new ParseFailure();
            ch = key.charAt(i);
            if (ch == 'u') {
                if (i + 4 >= key.length()) throw new ParseFailure();
                int value = 0;
                for (int digit = 0; digit < 4; digit++) {
                    char hex = key.charAt(++i);
                    int number = hex >= '0' && hex <= '9' ? hex - '0'
                            : hex >= 'a' && hex <= 'f' ? hex - 'a' + 10
                            : hex >= 'A' && hex <= 'F' ? hex - 'A' + 10 : -1;
                    if (number < 0) throw new ParseFailure();
                    value = value * 16 + number;
                }
                result.append((char) value);
            } else {
                result.append(switch (ch) { case 't' -> '\t'; case 'r' -> '\r'; case 'n' -> '\n'; case 'f' -> '\f'; default -> ch; });
            }
        }
        return result.toString();
    }

    private static int whitespaceEnd(String line) {
        int from = 0;
        while (from < line.length() && whitespace(line.charAt(from))) from++;
        return from;
    }

    private static boolean whitespace(char ch) { return ch == ' ' || ch == '\t' || ch == '\f'; }

    private static void add(List<Definition> keys, String key, String file, int start, int end) {
        if (!key.isEmpty()) keys.add(new Definition(canonical(key), file, start, end));
    }

    private static Map<String, Object> evidence(String file, int start, int end) {
        return Collections.unmodifiableMap(IndexDocument.object("file", file, "startLine", start, "endLine", end));
    }

    private static Map<String, Object> problem(String file) {
        return Collections.unmodifiableMap(IndexDocument.object("code", "CONFIG_FILE_PARSE_ERROR", "message", PARSE_ERROR,
                "evidence", evidence(file, 1, 1)));
    }

    private static void rejectSymlinks(Path path) throws IOException {
        Path checked = path.getRoot();
        for (Path segment : path) {
            checked = checked.resolve(segment);
            if (Files.isSymbolicLink(checked)) throw new IOException(INPUT_ERROR);
        }
    }

    private static final class ParseFailure extends IOException { }
}
