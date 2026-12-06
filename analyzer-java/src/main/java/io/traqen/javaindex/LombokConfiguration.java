package io.traqen.javaindex;

import java.io.IOException;
import java.io.InputStream;
import java.nio.ByteBuffer;
import java.nio.charset.CharacterCodingException;
import java.nio.charset.CodingErrorAction;
import java.nio.charset.StandardCharsets;
import java.nio.file.*;
import java.nio.file.attribute.BasicFileAttributes;
import java.security.MessageDigest;
import java.security.NoSuchAlgorithmException;
import java.util.*;
import java.util.regex.Matcher;
import java.util.regex.Pattern;
import javax.lang.model.SourceVersion;

/**
 * Invocation-local, bounded reader for the six modeled Lombok configuration keys.
 * Syntax and list ordering follow https://projectlombok.org/features/configuration.
 * Unlike Lombok's permissive boolean parser, invalid booleans are never interpreted as false.
 * Imports are deliberately unsupported: neither their paths nor their contents are accessed.
 */
final class LombokConfiguration {
    private static final String CHAIN = "lombok.accessors.chain";
    private static final String FLUENT = "lombok.accessors.fluent";
    private static final String PREFIX = "lombok.accessors.prefix";
    private static final String LOG_NAME = "lombok.log.fieldname";
    private static final String LOG_STATIC = "lombok.log.fieldisstatic";
    private static final String STOP = "config.stopbubbling";
    // A sentinel, not an additional read: any builder directive invalidates default Builder assumptions.
    private static final String BUILDER = "lombok.builder.*";
    private static final Set<String> BOOLEAN_KEYS = Set.of(CHAIN, FLUENT, LOG_STATIC, STOP);
    private static final Set<String> KEYS = Set.of(CHAIN, FLUENT, PREFIX, LOG_NAME, LOG_STATIC, STOP, BUILDER);
    private static final Pattern ASSIGNMENT = Pattern.compile("([A-Za-z][A-Za-z0-9_.-]*)\\s*([+-]?=)\\s*(.*)");
    private static final Pattern CLEAR = Pattern.compile("clear\\s+([A-Za-z][A-Za-z0-9_.-]*)", Pattern.CASE_INSENSITIVE);
    private static final Pattern IMPORT = Pattern.compile("import(?:\\s+.*)?", Pattern.CASE_INSENSITIVE);

    private final Path root;
    private final boolean noConfigValues;
    private final Map<Path, Optional<Parsed>> cache = new HashMap<>();
    private final SortedMap<String, String> hashes = new TreeMap<>();

    LombokConfiguration(Path repoRoot) {
        this(repoRoot, false);
    }

    LombokConfiguration(Path repoRoot, boolean noConfigValues) {
        root = Objects.requireNonNull(repoRoot, "repoRoot").toAbsolutePath().normalize();
        this.noConfigValues = noConfigValues;
    }

    /** Relative source paths are repository-relative. No source contents are read here. */
    Settings forSource(Path sourceFile) throws IOException {
        rejectSymlinks(root);
        if (!Files.isDirectory(root, LinkOption.NOFOLLOW_LINKS))
            throw new IOException("Lombok repository root must be an ordinary directory");
        Path supplied = Objects.requireNonNull(sourceFile, "sourceFile");
        Path source = (supplied.isAbsolute() ? supplied : root.resolve(supplied)).toAbsolutePath().normalize();
        if (!source.startsWith(root) || source.equals(root))
            throw new IOException("Lombok source must be within repository root");
        rejectSymlinks(source);
        if (!Files.isDirectory(source.getParent(), LinkOption.NOFOLLOW_LINKS))
            throw new IOException("Lombok source parent must be an ordinary directory");
        if (Files.exists(source, LinkOption.NOFOLLOW_LINKS) && !Files.isRegularFile(source, LinkOption.NOFOLLOW_LINKS))
            throw new IOException("Lombok source must be an ordinary file");

        List<Parsed> levels = new ArrayList<>();
        for (Path directory = source.getParent(); ; directory = directory.getParent()) {
            Parsed parsed = read(directory.resolve("lombok.config"));
            if (parsed != null) {
                levels.add(parsed);
                if (parsed.stopBubbling()) break;
            }
            if (directory.equals(root)) break;
        }

        Map<String, Boolean> booleans = new HashMap<>();
        List<String> prefixes = new ArrayList<>();
        String logName = "log";
        Set<String> invalidKeys = new HashSet<>();
        List<String> problems = new ArrayList<>();
        for (Parsed level : levels) {
            invalidKeys.addAll(level.invalidKeys());
            problems.addAll(level.problems());
        }
        // Apply parent first, then the closer files, preserving declaration order in each file.
        Collections.reverse(levels);
        for (Parsed level : levels) for (Directive directive : level.directives()) {
            String key = directive.key(), operator = directive.operator();
            if (key.equals(PREFIX)) {
                if (operator.equals("clear") || operator.equals("=")) prefixes.clear();
                if (!operator.equals("clear")) {
                    String value = (String) directive.value();
                    // Lombok lists contain unique entries; a repeated addition moves an item last.
                    prefixes.remove(value);
                    if (!operator.equals("-=")) prefixes.add(value);
                }
            } else if (key.equals(LOG_NAME)) {
                logName = directive.value() == null ? "log" : (String) directive.value();
            } else if (operator.equals("clear")) {
                booleans.remove(key);
            } else {
                booleans.put(key, (Boolean) directive.value());
            }
        }
        return new Settings(booleans, prefixes, logName, invalidKeys, problems);
    }

    /** Sorted, immutable provenance for every successfully read byte snapshot, even invalid files. */
    List<Map<String, Object>> sources() {
        List<Map<String, Object>> sources = new ArrayList<>();
        hashes.forEach((file, hash) -> {
            Map<String, Object> entry = new LinkedHashMap<>();
            entry.put("file", file);
            entry.put("sha256", hash);
            sources.add(Collections.unmodifiableMap(entry));
        });
        return List.copyOf(sources);
    }

    private Parsed read(Path file) throws IOException {
        if (!file.startsWith(root)) throw new IOException("Lombok configuration is outside repository root");
        rejectSymlinks(file);
        // One invocation uses the exact first-read configuration bytes, not a later on-disk revision.
        Optional<Parsed> existing = cache.get(file);
        if (existing != null) return existing.orElse(null);
        BasicFileAttributes attributes;
        try {
            attributes = Files.readAttributes(file, BasicFileAttributes.class, LinkOption.NOFOLLOW_LINKS);
        } catch (NoSuchFileException absent) {
            cache.put(file, Optional.empty());
            return null;
        }
        if (!attributes.isRegularFile()) throw new IOException("Lombok configuration must be an ordinary file: " + relative(file));
        if (noConfigValues) {
            // Metadata-only mode must not open or hash configuration contents. Unknown
            // directives cannot safely be replaced with Lombok's defaults.
            Parsed omitted = new Parsed(List.of(), KEYS,
                    List.of(relative(file) + ":1: configuration contents omitted by no-config-values"), true);
            cache.put(file, Optional.of(omitted));
            return omitted;
        }
        byte[] bytes;
        try (InputStream stream = Files.newInputStream(file, StandardOpenOption.READ, LinkOption.NOFOLLOW_LINKS)) {
            bytes = stream.readAllBytes();
        }
        String name = relative(file);
        hashes.put(name, sha256(bytes));
        Parsed parsed = parse(name, bytes);
        cache.put(file, Optional.of(parsed));
        return parsed;
    }

    private static Parsed parse(String file, byte[] bytes) {
        List<Directive> directives = new ArrayList<>();
        Set<String> invalidKeys = new HashSet<>();
        List<String> problems = new ArrayList<>();
        String text;
        try {
            text = StandardCharsets.UTF_8.newDecoder().onMalformedInput(CodingErrorAction.REPORT)
                    .onUnmappableCharacter(CodingErrorAction.REPORT).decode(ByteBuffer.wrap(bytes)).toString();
        } catch (CharacterCodingException invalid) {
            return new Parsed(List.of(), KEYS, List.of(file + ":1: invalid UTF-8 configuration"), true);
        }
        Boolean stop = null;
        boolean unknownBoundary = false;
        String[] lines = text.split("\\r\\n|\\n|\\r", -1);
        for (int index = 0; index < lines.length; index++) {
            String line = trimLine(lines[index]);
            if (line.isEmpty() || line.startsWith("#")) continue;
            String location = file + ":" + (index + 1) + ": ";
            if (IMPORT.matcher(line).matches()) {
                problems.add(location + "unsupported import directive (imports are not followed)");
                invalidKeys.addAll(KEYS);
                unknownBoundary = true;
                continue;
            }
            Matcher clear = CLEAR.matcher(line), assignment = ASSIGNMENT.matcher(line);
            String key, operator, value;
            if (clear.matches()) {
                key = canonical(clear.group(1));
                operator = "clear";
                value = null;
            } else if (assignment.matches()) {
                key = canonical(assignment.group(1));
                operator = assignment.group(2);
                value = assignment.group(3);
            } else {
                problems.add(location + "invalid configuration syntax");
                invalidKeys.addAll(KEYS);
                unknownBoundary = true;
                continue;
            }
            if (key.startsWith("lombok.builder.")) {
                invalidKeys.add(BUILDER);
                continue;
            }
            if (!KEYS.contains(key)) continue;
            if (!key.equals(PREFIX) && (operator.equals("+=") || operator.equals("-="))) {
                problems.add(location + "invalid list operator for " + key);
                invalidKeys.add(key);
                if (key.equals(STOP)) { invalidKeys.addAll(KEYS); unknownBoundary = true; }
                continue;
            }
            Object parsedValue = value;
            if (BOOLEAN_KEYS.contains(key)) {
                if (operator.equals("clear")) parsedValue = null;
                else if (value.equalsIgnoreCase("true")) parsedValue = true;
                else if (value.equalsIgnoreCase("false")) parsedValue = false;
                else {
                    problems.add(location + "invalid boolean value for " + key + " (expected true or false)");
                    invalidKeys.add(key);
                    if (key.equals(STOP)) { invalidKeys.addAll(KEYS); unknownBoundary = true; }
                    continue;
                }
                if (key.equals(STOP)) stop = (Boolean) parsedValue;
            } else if (key.equals(LOG_NAME) && value != null) {
                if (value.isEmpty()) parsedValue = null; // Lombok's IdentifierName treats empty as unset.
                else if (!SourceVersion.isIdentifier(value) || SourceVersion.isKeyword(value, SourceVersion.RELEASE_17)) {
                    problems.add(location + "invalid Java identifier for " + key);
                    invalidKeys.add(key);
                    continue;
                }
            }
            directives.add(new Directive(key, operator, parsedValue));
        }
        return new Parsed(List.copyOf(directives), Set.copyOf(invalidKeys), List.copyOf(problems),
                unknownBoundary || Boolean.TRUE.equals(stop));
    }

    private static String trimLine(String line) {
        int start = 0, end = line.length();
        while (start < end && (line.charAt(start) == ' ' || line.charAt(start) == '\t')) start++;
        while (end > start && (line.charAt(end - 1) == ' ' || line.charAt(end - 1) == '\t')) end--;
        return line.substring(start, end);
    }
    private String relative(Path file) { return root.relativize(file).toString().replace('\\', '/'); }
    private static String canonical(String key) { return Objects.requireNonNull(key, "key").toLowerCase(Locale.ROOT); }
    private static String sha256(byte[] bytes) {
        try { return HexFormat.of().formatHex(MessageDigest.getInstance("SHA-256").digest(bytes)); }
        catch (NoSuchAlgorithmException impossible) { throw new IllegalStateException("SHA-256 is unavailable", impossible); }
    }
    private static void rejectSymlinks(Path path) throws IOException {
        Path checked = path.getRoot();
        for (Path segment : path) {
            checked = checked.resolve(segment);
            if (Files.isSymbolicLink(checked)) throw new IOException("Lombok paths must not contain symbolic links");
        }
    }

    private record Directive(String key, String operator, Object value) { }
    private record Parsed(List<Directive> directives, Set<String> invalidKeys, List<String> problems, boolean stopBubbling) { }

    /**
     * Immutable effective options. Call valid(key) before using an option whose default would affect
     * generated members. Parse problems remain conservative even if another declaration overrides
     * the offending value; a malformed stop/import can affect every key and stops parent traversal.
     */
    static final class Settings {
        private final Map<String, Boolean> booleans;
        private final List<String> prefixes;
        private final String logName;
        private final Set<String> invalidKeys;
        private final List<String> problems;

        private Settings(Map<String, Boolean> booleans, List<String> prefixes, String logName,
                         Set<String> invalidKeys, List<String> problems) {
            this.booleans = Map.copyOf(booleans);
            this.prefixes = List.copyOf(prefixes);
            this.logName = logName;
            this.invalidKeys = Set.copyOf(invalidKeys);
            this.problems = List.copyOf(problems);
        }

        Optional<Boolean> booleanValue(String key) {
            String name = canonical(key);
            return valid(name) ? Optional.ofNullable(booleans.get(name)) : Optional.empty();
        }
        List<String> prefixes() { return prefixes; }
        String logFieldName() { return logName; }
        boolean valid() { return problems.isEmpty(); }
        boolean valid(String key) { String name = canonical(key); return KEYS.contains(name) && !invalidKeys.contains(name); }
        List<String> problems() { return problems; }
    }
}
