package io.traqen.javaindex;

import com.fasterxml.jackson.core.JsonParser;
import com.fasterxml.jackson.databind.DeserializationFeature;
import com.fasterxml.jackson.databind.JsonNode;
import com.fasterxml.jackson.databind.ObjectMapper;
import java.io.IOException;
import java.io.InputStream;
import java.io.StringReader;
import java.nio.ByteBuffer;
import java.nio.channels.Channels;
import java.nio.charset.CodingErrorAction;
import java.nio.charset.StandardCharsets;
import java.nio.file.Files;
import java.nio.file.LinkOption;
import java.nio.file.OpenOption;
import java.nio.file.Path;
import java.nio.file.StandardOpenOption;
import java.util.ArrayDeque;
import java.util.ArrayList;
import java.util.Collections;
import java.util.Comparator;
import java.util.Deque;
import java.util.HashSet;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Locale;
import java.util.Map;
import java.util.Objects;
import java.util.Properties;
import java.util.Set;

/**
 * Source-validated, opt-in framework path and job rules. No repository code is loaded or run.
 *
 * <p>Rule JSON requires {@code rules} and optionally accepts {@code jobRules}. Each path rule requires {@code id},
 * {@code description}, {@code prefix}, {@code annotation} (fully-qualified),
 * {@code packagePattern}, nonempty {@code basis}, {@code overrideKeys}, and
 * {@code configFiles}. Every basis requires file/startLine/endLine/snippet. All
 * repository references are explicit relative paths; Java evidence is restricted
 * to src/main/java, and configuration to the named YAML/properties files.</p>
 *
 * <p>Only block YAML mappings, ordinary sequences, quoted/plain scalar values,
 * and literal/folded block scalars are inspected. Unsupported YAML constructs
 * (including flow collections, aliases, anchors, tags and complex keys) fail
 * closed. Values are never interpreted as deployment settings.</p>
 */
public final class FrameworkRules {
    private static final ObjectMapper JSON = new ObjectMapper()
            .enable(JsonParser.Feature.STRICT_DUPLICATE_DETECTION)
            .enable(DeserializationFeature.FAIL_ON_TRAILING_TOKENS);
    private static final Set<String> RULE_FIELDS = Set.of("id", "description", "prefix", "annotation",
            "packagePattern", "basis", "overrideKeys", "configFiles");
    private static final Set<String> JOB_RULE_FIELDS = Set.of("id", "description", "handlerInterface", "entryMethod",
            "paramTypes", "componentAnnotation", "beanNameRule", "basis");
    private static final Set<String> CALLBACK_RULE_FIELDS = Set.of("id", "description", "interfaceType", "method", "paramTypes", "trigger", "basis");
    private static final Set<String> BASIS_FIELDS = Set.of("file", "startLine", "endLine", "snippet");
    private final List<Rule> rules;
    private final List<JobRule> jobRules;
    private final List<CallbackRule> callbackRules;
    private final List<Map<String, Object>> nodes;
    private final List<Map<String, Object>> diagnostics;

    private FrameworkRules(List<Rule> rules, List<JobDefinition> jobs, List<CallbackDefinition> callbacks,
                           List<Map<String, Object>> diagnostics) {
        this.rules = List.copyOf(rules);
        this.jobRules = jobs.stream().map(JobDefinition::rule).toList();
        this.callbackRules = callbacks.stream().map(CallbackDefinition::rule).toList();
        List<Map<String, Object>> allNodes = new ArrayList<>(rules.stream().map(Rule::node).toList());
        jobs.forEach(job -> allNodes.add(job.node()));
        callbacks.forEach(callback -> allNodes.add(callback.node()));
        allNodes.sort(Comparator.comparing(node -> node.get("id").toString()));
        this.nodes = List.copyOf(allNodes);
        this.diagnostics = new ArrayList<>(diagnostics);
    }

    /** The signature uses fully-qualified, erased parameter types; source evidence is in nodes(). */
    public record JobRule(String id, String description, String handlerInterface, String entryMethod,
                          List<String> paramTypes, String componentAnnotation, String beanNameRule, boolean valid) {
        public JobRule { paramTypes = List.copyOf(paramTypes); }
    }

    private record JobDefinition(JobRule rule, List<Basis> basis) {
        Map<String, Object> node() {
            return object("id", "rule:" + rule.id, "kind", "rule", "description", rule.description,
                    "evidence", basis.get(0).evidence(), "basis", basis.stream().map(Basis::value).toList(), "valid", rule.valid);
        }
    }

    public List<JobRule> jobRules() { return jobRules; }

    /** Declarative timing metadata only; it never proves invocation or registration API behavior. */
    public record CallbackRule(String id, String description, String interfaceType, String method,
                               List<String> paramTypes, String trigger, boolean valid) {
        public CallbackRule { paramTypes = List.copyOf(paramTypes); }
    }
    private record CallbackDefinition(CallbackRule rule, List<Basis> basis) {
        Map<String, Object> node() {
            return object("id", "rule:" + rule.id, "kind", "rule", "description", rule.description,
                    "evidence", basis.get(0).evidence(), "basis", basis.stream().map(Basis::value).toList(), "valid", rule.valid);
        }
    }
    public List<CallbackRule> callbackRules() { return callbackRules; }

    public record Decision(String path, boolean resolved, boolean applicable, boolean valid, List<String> ruleIds) {
        public Decision {
            Objects.requireNonNull(path, "path");
            ruleIds = List.copyOf(ruleIds);
        }
    }

    private record Basis(String file, int startLine, int endLine, String snippet) {
        Map<String, Object> evidence() { return object("file", file, "startLine", startLine, "endLine", endLine); }
        Map<String, Object> value() { return object("file", file, "startLine", startLine, "endLine", endLine, "snippet", snippet); }
    }

    private record Rule(String id, String description, String prefix, String annotation, String packagePattern,
                        List<Basis> basis, List<String> overrideKeys, List<String> configFiles, boolean valid) {
        Map<String, Object> node() {
            return object("id", "rule:" + id, "kind", "rule", "description", description,
                    "evidence", basis.get(0).evidence(), "basis", basis.stream().map(Basis::value).toList(), "valid", valid);
        }
    }

    public static FrameworkRules none() { return new FrameworkRules(List.of(), List.of(), List.of(), List.of()); }

    public static FrameworkRules load(Path repoRoot, Path ruleFile) throws IOException {
        Objects.requireNonNull(repoRoot, "repoRoot");
        Objects.requireNonNull(ruleFile, "ruleFile");
        Path root = repoRoot.toAbsolutePath().normalize();
        requireNoLinks(root);
        if (!Files.isDirectory(root, LinkOption.NOFOLLOW_LINKS)) throw new IOException("Repository root is not a directory");
        JsonNode document = JSON.readTree(readRegularFile(ruleFile.toAbsolutePath().normalize()));
        Set<String> documentFields = new HashSet<>(Set.of("rules"));
        if (document != null && document.has("jobRules")) documentFields.add("jobRules");
        if (document != null && document.has("callbackRules")) documentFields.add("callbackRules");
        fields(document, documentFields, "rule document");
        JsonNode definitions = array(document, "rules");
        List<Rule> parsed = new ArrayList<>();
        Set<String> ids = new HashSet<>();
        for (JsonNode definition : definitions) {
            fields(definition, RULE_FIELDS, "rule");
            String id = text(definition, "id");
            if (!id.matches("[A-Za-z0-9][A-Za-z0-9._-]*") || !ids.add(id))
                throw new IOException("Rule ID must be unique and contain only letters, digits, '.', '_' or '-'");
            String description = text(definition, "description");
            String prefix = text(definition, "prefix");
            if (!prefix.startsWith("/") || prefix.chars().anyMatch(Character::isWhitespace)
                    || prefix.chars().anyMatch(Character::isISOControl) || prefix.contains("${"))
                throw new IOException("Rule prefix must be a literal absolute URL path");
            String annotation = text(definition, "annotation");
            if (!annotation.matches("[\\p{javaJavaIdentifierStart}][\\p{javaJavaIdentifierPart}]*(\\.[\\p{javaJavaIdentifierStart}][\\p{javaJavaIdentifierPart}]*)+"))
                throw new IOException("Rule annotation must be fully qualified");
            String pattern = text(definition, "packagePattern");
            try { AntPackageMatcher.validatePattern(pattern); }
            catch (IllegalArgumentException ex) { throw new IOException("Unsupported rule packagePattern", ex); }
            List<Basis> basis = new ArrayList<>();
            for (JsonNode value : array(definition, "basis")) {
                fields(value, BASIS_FIELDS, "basis");
                String file = text(value, "file");
                repositoryPath(file);
                int start = positiveInt(value, "startLine"), end = positiveInt(value, "endLine");
                if (end < start) throw new IOException("Basis endLine is before startLine");
                basis.add(new Basis(file, start, end, text(value, "snippet").replace("\r\n", "\n")));
            }
            if (basis.isEmpty()) throw new IOException("Rule basis must not be empty");
            List<String> overrides = strings(definition, "overrideKeys");
            for (String key : overrides) {
                if (!key.matches("[A-Za-z0-9_-]+(\\.[A-Za-z0-9_-]+)*")) throw new IOException("Invalid override key");
            }
            List<String> files = strings(definition, "configFiles");
            for (String file : files) repositoryPath(file);
            if (!overrides.isEmpty() && files.isEmpty()) throw new IOException("Override keys require explicit configuration files");
            parsed.add(new Rule(id, description, prefix, annotation, pattern, List.copyOf(basis), overrides, files, true));
        }
        parsed.sort(Comparator.comparing(Rule::id));
        List<Rule> validated = new ArrayList<>();
        List<Map<String, Object>> diagnostics = new ArrayList<>();
        for (Rule rule : parsed) {
            boolean valid = true;
            for (Basis basis : rule.basis) {
                try {
                    Path path = repositoryFile(root, basis.file, true);
                    List<String> lines = readRegularFile(path).lines().toList();
                    if (basis.endLine > lines.size() || !String.join("\n", lines.subList(basis.startLine - 1, basis.endLine)).contains(basis.snippet)) {
                        valid = false;
                        diagnostic(diagnostics, "FRAMEWORK_RULE_BASIS_INVALID", rule.id + ": required source snippet is absent from the declared line range", basis.evidence());
                    }
                } catch (IOException ex) {
                    valid = false;
                    diagnostic(diagnostics, "FRAMEWORK_RULE_BASIS_INVALID", rule.id + ": source evidence is missing, unsafe or unreadable", basis.evidence());
                }
            }
            for (String file : rule.configFiles) {
                Map<String, Object> evidence = evidence(file, 1);
                try {
                    Path path = repositoryFile(root, file, false);
                    String content = readRegularFile(path);
                    List<ConfigKey> keys = file.endsWith(".properties") ? propertiesKeys(content) : yamlKeys(content);
                    for (ConfigKey key : keys) {
                        if (rule.overrideKeys.stream().anyMatch(override -> key.affects(override))) {
                            valid = false;
                            diagnostic(diagnostics, "FRAMEWORK_RULE_CONFIG_OVERRIDE", rule.id + ": listed override key or ancestor replacement is present: " + key.name,
                                    evidence(file, key.line));
                        }
                    }
                } catch (UnsupportedYaml ex) {
                    valid = false;
                    diagnostic(diagnostics, "FRAMEWORK_RULE_CONFIG_UNSUPPORTED", rule.id + ": cannot safely inspect YAML: " + ex.getMessage(), evidence(file, ex.line));
                } catch (IOException | IllegalArgumentException ex) {
                    valid = false;
                    diagnostic(diagnostics, "FRAMEWORK_RULE_CONFIG_UNREADABLE", rule.id + ": listed configuration is missing, unsafe, malformed or unreadable", evidence);
                }
            }
            validated.add(new Rule(rule.id, rule.description, rule.prefix, rule.annotation, rule.packagePattern,
                    rule.basis, rule.overrideKeys, rule.configFiles, valid));
        }
        List<JobDefinition> jobs = new ArrayList<>();
        if (document.has("jobRules")) for (JsonNode definition : array(document, "jobRules")) {
            fields(definition, JOB_RULE_FIELDS, "job rule");
            String id = text(definition, "id");
            if (!id.matches("[A-Za-z0-9][A-Za-z0-9._-]*") || !ids.add(id))
                throw new IOException("Rule ID must be unique and contain only letters, digits, '.', '_' or '-'");
            String description = text(definition, "description");
            String handler = text(definition, "handlerInterface"), component = text(definition, "componentAnnotation");
            if (!qualifiedName(handler) || !qualifiedName(component))
                throw new IOException("Job handlerInterface and componentAnnotation must be fully qualified");
            String method = text(definition, "entryMethod");
            if (!identifier(method)) throw new IOException("Job entryMethod must be a Java identifier");
            // Repeated parameter types are legal (e.g. execute(String, String)); this is a signature, not a set.
            List<String> params = new ArrayList<>();
            for (JsonNode parameter : array(definition, "paramTypes")) {
                if (!parameter.isTextual() || !erasedParameterType(parameter.textValue()))
                    throw new IOException("Job paramTypes must be fully-qualified erased Java types");
                params.add(parameter.textValue());
            }
            String beanRule = text(definition, "beanNameRule");
            if (!beanRule.equals("lowercase_first_character")) throw new IOException("Unsupported job beanNameRule");
            List<Basis> basis = new ArrayList<>();
            for (JsonNode value : array(definition, "basis")) {
                fields(value, BASIS_FIELDS, "basis");
                String file = text(value, "file");
                repositoryPath(file);
                int start = positiveInt(value, "startLine"), end = positiveInt(value, "endLine");
                if (end < start) throw new IOException("Basis endLine is before startLine");
                basis.add(new Basis(file, start, end, text(value, "snippet").replace("\r\n", "\n")));
            }
            if (basis.isEmpty()) throw new IOException("Rule basis must not be empty");
            boolean valid = true;
            for (Basis proof : basis) {
                try {
                    Path path = repositoryFile(root, proof.file, true);
                    List<String> lines = readRegularFile(path).lines().toList();
                    if (proof.endLine > lines.size() || !String.join("\n", lines.subList(proof.startLine - 1, proof.endLine)).contains(proof.snippet)) {
                        valid = false;
                        diagnostic(diagnostics, "FRAMEWORK_RULE_BASIS_INVALID", id + ": required source snippet is absent from the declared line range", proof.evidence());
                    }
                } catch (IOException ex) {
                    valid = false;
                    diagnostic(diagnostics, "FRAMEWORK_RULE_BASIS_INVALID", id + ": source evidence is missing, unsafe or unreadable", proof.evidence());
                }
            }
            jobs.add(new JobDefinition(new JobRule(id, description, handler, method, params, component, beanRule, valid), List.copyOf(basis)));
        }
        jobs.sort(Comparator.comparing(job -> job.rule.id));
        List<CallbackDefinition> callbacks = new ArrayList<>();
        if (document.has("callbackRules")) for (JsonNode definition : array(document, "callbackRules")) {
            fields(definition, CALLBACK_RULE_FIELDS, "callback rule");
            String id = text(definition, "id");
            if (!id.matches("[A-Za-z0-9][A-Za-z0-9._-]*") || !ids.add(id))
                throw new IOException("Rule ID must be unique and contain only letters, digits, '.', '_' or '-'");
            String description = text(definition, "description");
            String interfaceType = text(definition, "interfaceType"), method = text(definition, "method");
            if (!qualifiedName(interfaceType) || !identifier(method)) throw new IOException("Invalid callback interfaceType or method");
            String trigger = text(definition, "trigger");
            if (!trigger.matches("[a-z][a-z0-9_]*")) throw new IOException("Invalid callback trigger");
            List<String> params = new ArrayList<>();
            for (JsonNode parameter : array(definition, "paramTypes")) {
                if (!parameter.isTextual() || !erasedParameterType(parameter.textValue()))
                    throw new IOException("Callback paramTypes must be fully-qualified erased Java types");
                params.add(parameter.textValue());
            }
            List<Basis> basis = new ArrayList<>();
            for (JsonNode value : array(definition, "basis")) {
                fields(value, BASIS_FIELDS, "basis");
                String file = text(value, "file");
                repositoryPath(file);
                int start = positiveInt(value, "startLine"), end = positiveInt(value, "endLine");
                if (end < start) throw new IOException("Basis endLine is before startLine");
                basis.add(new Basis(file, start, end, text(value, "snippet").replace("\r\n", "\n")));
            }
            if (basis.isEmpty()) throw new IOException("Rule basis must not be empty");
            boolean valid = true;
            for (Basis proof : basis) {
                try {
                    List<String> lines = readRegularFile(repositoryFile(root, proof.file, true)).lines().toList();
                    if (proof.endLine > lines.size() || !String.join("\n", lines.subList(proof.startLine - 1, proof.endLine)).contains(proof.snippet)) {
                        valid = false;
                        diagnostic(diagnostics, "FRAMEWORK_RULE_BASIS_INVALID", id + ": required source snippet is absent from the declared line range", proof.evidence());
                    }
                } catch (IOException ex) {
                    valid = false;
                    diagnostic(diagnostics, "FRAMEWORK_RULE_BASIS_INVALID", id + ": source evidence is missing, unsafe or unreadable", proof.evidence());
                }
            }
            callbacks.add(new CallbackDefinition(new CallbackRule(id, description, interfaceType, method, params, trigger, valid), List.copyOf(basis)));
        }
        callbacks.sort(Comparator.comparing(callback -> callback.rule.id));
        return new FrameworkRules(validated, jobs, callbacks, diagnostics);
    }

    private static boolean identifier(String name) {
        return javax.lang.model.SourceVersion.isIdentifier(name) && !javax.lang.model.SourceVersion.isKeyword(name);
    }

    private static boolean qualifiedName(String name) {
        String[] parts = name.split("\\.", -1);
        if (parts.length < 2) return false;
        for (String part : parts) if (!identifier(part)) return false;
        return true;
    }

    private static boolean erasedParameterType(String name) {
        while (name.endsWith("[]")) name = name.substring(0, name.length() - 2);
        return Set.of("boolean", "byte", "short", "int", "long", "char", "float", "double").contains(name) || qualifiedName(name);
    }

    // A prefix rule alone cannot turn an arbitrary annotation into a controller.
    Set<String> controllerAnnotations(String packageName, Map<String, String> declarations) {
        Set<String> result = new HashSet<>();
        for (Rule rule : rules) {
            if (rule.valid && AntPackageMatcher.matches(rule.packagePattern, packageName)
                    && rule.basis.stream().anyMatch(b -> b.file.equals(declarations.get(rule.annotation))))
                result.add(rule.annotation);
        }
        return result;
    }

    public Decision apply(String packageName, Set<String> fullyQualifiedAnnotations, String declaredPath, boolean declaredResolved) {
        Objects.requireNonNull(packageName, "packageName");
        Objects.requireNonNull(fullyQualifiedAnnotations, "fullyQualifiedAnnotations");
        Objects.requireNonNull(declaredPath, "declaredPath");
        List<Rule> matching = rules.stream().filter(rule -> fullyQualifiedAnnotations.contains(rule.annotation)
                && AntPackageMatcher.matches(rule.packagePattern, packageName)).toList();
        List<String> ids = matching.stream().map(Rule::id).toList();
        if (matching.isEmpty()) return new Decision(declaredPath, declaredResolved, false, true, ids);
        if (matching.size() > 1) {
            Map<String, Object> conflict = object("code", "FRAMEWORK_RULE_AMBIGUOUS",
                    "message", "Multiple framework rules match package " + packageName + "; no precedence inferred: " + String.join(", ", ids),
                    "evidence", matching.get(0).basis.get(0).evidence());
            if (!diagnostics.contains(conflict)) diagnostics.add(conflict);
            return new Decision(declaredPath, false, true, false, ids);
        }
        Rule rule = matching.get(0);
        if (!rule.valid) return new Decision(declaredPath, false, true, false, ids);
        if (!declaredResolved) return new Decision(declaredPath, false, true, true, ids);
        return new Decision(normalize(rule.prefix + "/" + declaredPath), true, true, true, ids);
    }

    /** Rule validity records source/config validation; contextual overlaps are diagnosed by apply. */
    public List<Map<String, Object>> nodes() { return nodes; }

    public List<Map<String, Object>> diagnostics() {
        return diagnostics.stream().distinct().sorted(Comparator
                .comparing((Map<String, Object> value) -> evidenceOf(value).get("file").toString())
                .thenComparingInt(value -> (Integer) evidenceOf(value).get("startLine"))
                .thenComparing(value -> value.get("code").toString())
                .thenComparing(value -> value.get("message").toString())).toList();
    }

    private static Map<?, ?> evidenceOf(Map<String, Object> value) { return (Map<?, ?>) value.get("evidence"); }

    private static String normalize(String path) {
        String result = ("/" + path).replaceAll("/{2,}", "/");
        while (result.length() > 1 && result.endsWith("/")) result = result.substring(0, result.length() - 1);
        return result;
    }

    private static void repositoryPath(String file) throws IOException {
        if (file.isBlank() || file.startsWith("/") || file.matches("^[A-Za-z]:.*") || file.indexOf('\\') >= 0
                || file.chars().anyMatch(Character::isISOControl)) throw new IOException("Repository paths must be relative and use '/' separators");
        for (String part : file.split("/", -1)) {
            if (part.isEmpty() || part.equals(".") || part.equals("..")) throw new IOException("Repository paths must not contain empty, '.' or '..' segments");
        }
    }

    private static Path repositoryFile(Path root, String file, boolean source) throws IOException {
        repositoryPath(file);
        for (String part : file.split("/")) {
            if (part.equals("target") || part.equals("classes") || part.endsWith(".class"))
                throw new IOException("Build outputs are not allowed as evidence or configuration");
        }
        if (source) {
            if (!file.endsWith(".java") || !("/" + file).contains("/src/main/java/"))
                throw new IOException("Source evidence must be src/main/java Java source");
        } else if (!file.endsWith(".yaml") && !file.endsWith(".yml") && !file.endsWith(".properties")) {
            throw new IOException("Only explicitly listed YAML/properties configuration may be read");
        }
        Path result = root.resolve(file).normalize();
        if (!result.startsWith(root)) throw new IOException("Repository reference escapes root");
        return result;
    }

    private static void requireNoLinks(Path path) throws IOException {
        Path current = path.getRoot();
        for (Path part : path) {
            current = current.resolve(part);
            if (Files.isSymbolicLink(current)) throw new IOException("Symbolic links are not allowed");
        }
    }

    private static String readRegularFile(Path path) throws IOException {
        requireNoLinks(path);
        if (!Files.isRegularFile(path, LinkOption.NOFOLLOW_LINKS)) throw new IOException("Expected a regular, non-symbolic-link file");
        Set<OpenOption> options = Set.of(StandardOpenOption.READ, LinkOption.NOFOLLOW_LINKS);
        try (InputStream input = Channels.newInputStream(Files.newByteChannel(path, options))) {
            return StandardCharsets.UTF_8.newDecoder().onMalformedInput(CodingErrorAction.REPORT)
                    .onUnmappableCharacter(CodingErrorAction.REPORT).decode(ByteBuffer.wrap(input.readAllBytes())).toString();
        }
    }

    private static void fields(JsonNode node, Set<String> expected, String label) throws IOException {
        if (node == null || !node.isObject()) throw new IOException("Expected JSON object for " + label);
        Set<String> actual = new HashSet<>();
        node.fieldNames().forEachRemaining(actual::add);
        if (!actual.equals(expected)) throw new IOException("Missing or unknown fields in " + label);
    }

    private static String text(JsonNode node, String key) throws IOException {
        JsonNode value = node.get(key);
        if (value == null || !value.isTextual() || value.textValue().isBlank()) throw new IOException("Expected nonempty string: " + key);
        return value.textValue();
    }

    private static int positiveInt(JsonNode node, String key) throws IOException {
        JsonNode value = node.get(key);
        if (value == null || !value.isIntegralNumber() || !value.canConvertToInt() || value.intValue() < 1)
            throw new IOException("Expected positive line number: " + key);
        return value.intValue();
    }

    private static JsonNode array(JsonNode node, String key) throws IOException {
        JsonNode value = node.get(key);
        if (value == null || !value.isArray()) throw new IOException("Expected array: " + key);
        return value;
    }

    private static List<String> strings(JsonNode node, String key) throws IOException {
        List<String> values = new ArrayList<>();
        for (JsonNode value : array(node, key)) {
            if (!value.isTextual() || value.textValue().isBlank()) throw new IOException("Expected nonempty string in " + key);
            values.add(value.textValue());
        }
        if (new HashSet<>(values).size() != values.size()) throw new IOException("Duplicate value in " + key);
        return List.copyOf(values);
    }

    private static Map<String, Object> object(Object... pairs) {
        Map<String, Object> result = new LinkedHashMap<>();
        for (int i = 0; i < pairs.length; i += 2) result.put((String) pairs[i], pairs[i + 1]);
        return Collections.unmodifiableMap(result);
    }

    private static Map<String, Object> evidence(String file, int line) {
        return object("file", file, "startLine", line, "endLine", line);
    }

    private static void diagnostic(List<Map<String, Object>> into, String code, String message, Map<String, Object> evidence) {
        into.add(object("code", code, "message", message, "evidence", evidence));
    }

    private record ConfigKey(String name, int line, boolean scalar) {
        boolean affects(String override) {
            String actual = canonical(name), wanted = canonical(override);
            return actual.equals(wanted) || actual.startsWith(wanted + ".") || (scalar && wanted.startsWith(actual + "."));
        }
    }

    private static String canonical(String key) { return key.replace("-", "").replace("_", "").toLowerCase(Locale.ROOT); }

    private static List<ConfigKey> propertiesKeys(String content) throws IOException {
        if (content.startsWith("\uFEFF")) content = content.substring(1);
        List<ConfigKey> keys = new ArrayList<>();
        String[] lines = content.split("\\R", -1);
        for (int index = 0; index < lines.length; index++) {
            int start = index + 1;
            String logical = lines[index];
            String trimmed = logical.stripLeading();
            if (trimmed.isEmpty() || trimmed.startsWith("#") || trimmed.startsWith("!")) continue;
            while (oddTrailingBackslashes(logical)) {
                logical = logical.substring(0, logical.length() - 1);
                if (++index >= lines.length) break;
                logical += lines[index].replaceFirst("^[ \\t\\f]+", "");
            }
            Properties values = new Properties();
            values.load(new StringReader(logical));
            for (String key : values.stringPropertyNames()) keys.add(new ConfigKey(key, start, true));
        }
        return keys;
    }

    private static boolean oddTrailingBackslashes(String line) {
        int count = 0;
        for (int i = line.length() - 1; i >= 0 && line.charAt(i) == '\\'; i--) count++;
        return count % 2 == 1;
    }

    private record YamlLevel(int indent, String name, int keyIndex) { }

    private static void popYamlParent(Deque<YamlLevel> parents, List<ConfigKey> keys) {
        YamlLevel level = parents.removeLast();
        // An empty mapping value without a following child is YAML null, not an object.
        if (level.keyIndex >= 0 && keys.size() == level.keyIndex + 1) {
            ConfigKey key = keys.get(level.keyIndex);
            keys.set(level.keyIndex, new ConfigKey(key.name, key.line, true));
        }
    }

    private static final class UnsupportedYaml extends Exception {
        final int line;
        UnsupportedYaml(int line, String message) { super(message); this.line = line; }
    }

    private static List<ConfigKey> yamlKeys(String content) throws UnsupportedYaml {
        List<ConfigKey> keys = new ArrayList<>();
        Deque<YamlLevel> parents = new ArrayDeque<>();
        int blockScalarIndent = -1;
        String[] lines = content.split("\\R", -1);
        for (int index = 0; index < lines.length; index++) {
            int lineNumber = index + 1;
            String raw = lines[index];
            if (index == 0 && raw.startsWith("\uFEFF")) raw = raw.substring(1);
            int indent = 0;
            while (indent < raw.length() && raw.charAt(indent) == ' ') indent++;
            if (indent == raw.length()) continue;
            if (blockScalarIndent >= 0 && indent > blockScalarIndent) continue;
            blockScalarIndent = -1;
            if (raw.charAt(indent) == '\t') throw new UnsupportedYaml(lineNumber, "tab indentation");
            String line = stripYamlComment(raw.substring(indent), lineNumber).stripTrailing();
            if (line.isBlank()) continue;
            if (line.equals("---") || line.equals("...")) {
                while (!parents.isEmpty()) popYamlParent(parents, keys);
                continue;
            }
            if (line.startsWith("%")) throw new UnsupportedYaml(lineNumber, "directives");
            while (!parents.isEmpty() && parents.peekLast().indent >= indent) popYamlParent(parents, keys);
            String parent = parents.isEmpty() ? "" : parents.peekLast().name;
            if (line.equals("-") || line.startsWith("- ")) {
                if (parent.isEmpty()) throw new UnsupportedYaml(lineNumber, "root sequences");
                // A sequence replacing a relevant object is an ancestor scalar replacement.
                keys.add(new ConfigKey(parent, lineNumber, true));
                String item = line.length() == 1 ? "" : line.substring(2).stripLeading();
                if (item.startsWith("|") || item.startsWith(">")) blockScalarIndent = indent;
                else rejectYamlConstruct(item, lineNumber);
                // Mapping entries below a sequence belong to an indexed object, not the root.
                parents.addLast(new YamlLevel(indent, parent + ".[]", -1));
                continue;
            }
            int colon = yamlColon(line, lineNumber);
            if (colon < 0) throw new UnsupportedYaml(lineNumber, "non-mapping continuation or complex key");
            String key = yamlKey(line.substring(0, colon).strip(), lineNumber);
            if (key.equals("<<")) throw new UnsupportedYaml(lineNumber, "merge keys");
            String fullName = parent.isEmpty() ? key : parent + "." + key;
            String value = line.substring(colon + 1).stripLeading();
            keys.add(new ConfigKey(fullName, lineNumber, !value.isEmpty()));
            if (value.isEmpty()) parents.addLast(new YamlLevel(indent, fullName, keys.size() - 1));
            else if (value.matches("[|>][1-9]?[+-]?|[|>][+-][1-9]?")) blockScalarIndent = indent;
            else rejectYamlConstruct(value, lineNumber);
        }
        while (!parents.isEmpty()) popYamlParent(parents, keys);
        return keys;
    }

    private static void rejectYamlConstruct(String value, int line) throws UnsupportedYaml {
        if (value.isEmpty()) return;
        if ("{[&*!?".indexOf(value.charAt(0)) >= 0) throw new UnsupportedYaml(line, "flow collections, anchors, aliases, tags or complex keys");
        if (yamlColon(value, line) >= 0) throw new UnsupportedYaml(line, "inline mappings or invalid plain scalar");
    }

    private static String yamlKey(String key, int line) throws UnsupportedYaml {
        if (key.startsWith("\"")) {
            try {
                JsonNode parsed = JSON.readTree(key);
                if (parsed == null || !parsed.isTextual()) throw new IOException("Not a quoted key");
                return parsed.textValue();
            } catch (IOException ex) { throw new UnsupportedYaml(line, "unsupported quoted key"); }
        }
        if (key.startsWith("'")) {
            if (key.length() < 2 || !key.endsWith("'")) throw new UnsupportedYaml(line, "unterminated quoted key");
            return key.substring(1, key.length() - 1).replace("''", "'");
        }
        if (!key.matches("[\\p{L}\\p{N}_$./-]+") && !key.equals("<<")) throw new UnsupportedYaml(line, "unsupported plain key");
        return key;
    }

    private static int yamlColon(String value, int line) throws UnsupportedYaml {
        char quote = 0;
        for (int i = 0; i < value.length(); i++) {
            char c = value.charAt(i);
            if (quote != 0) {
                if (quote == '"' && c == '\\') { i++; continue; }
                if (c == quote) {
                    if (quote == '\'' && i + 1 < value.length() && value.charAt(i + 1) == '\'') { i++; continue; }
                    quote = 0;
                }
            } else if ((c == '\'' || c == '"') && (i == 0 || Character.isWhitespace(value.charAt(i - 1)))) quote = c;
            else if (c == ':' && (i + 1 == value.length() || Character.isWhitespace(value.charAt(i + 1)))) return i;
        }
        if (quote != 0) throw new UnsupportedYaml(line, "multiline quoted values");
        return -1;
    }

    private static String stripYamlComment(String value, int line) throws UnsupportedYaml {
        char quote = 0;
        for (int i = 0; i < value.length(); i++) {
            char c = value.charAt(i);
            if (quote != 0) {
                if (quote == '"' && c == '\\') { i++; continue; }
                if (c == quote) {
                    if (quote == '\'' && i + 1 < value.length() && value.charAt(i + 1) == '\'') { i++; continue; }
                    quote = 0;
                }
            } else if ((c == '\'' || c == '"') && (i == 0 || Character.isWhitespace(value.charAt(i - 1)))) quote = c;
            else if (c == '#' && (i == 0 || Character.isWhitespace(value.charAt(i - 1)))) return value.substring(0, i);
        }
        if (quote != 0) throw new UnsupportedYaml(line, "multiline quoted values");
        return value;
    }
}
