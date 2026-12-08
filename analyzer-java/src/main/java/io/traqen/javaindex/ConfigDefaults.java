package io.traqen.javaindex;

import com.fasterxml.jackson.core.type.TypeReference;
import com.fasterxml.jackson.databind.ObjectMapper;
import com.github.javaparser.*;
import com.github.javaparser.ast.*;
import com.github.javaparser.ast.body.*;
import com.github.javaparser.ast.expr.*;
import java.io.IOException;
import java.math.*;
import java.nio.file.*;
import java.nio.file.attribute.BasicFileAttributes;
import java.util.*;
import static io.traqen.javaindex.IndexDocument.object;

/** Syntax-only final post-pass. Never evaluates application code or reads configuration values. */
public final class ConfigDefaults {
    private record Constant(ConfigLinkage.Source source, VariableDeclarator variable) { }
    private record Literal(Object value, Map<String, Object> evidence) { }
    private final List<ConfigLinkage.Source> sources;
    private final Map<String, ConfigLinkage.Source> types = new TreeMap<>();
    private final Map<String, List<ConfigLinkage.Source>> files = new TreeMap<>();
    private ConfigDefaults(List<ConfigLinkage.Source> sources) {
        this.sources = sources;
        Set<String> duplicate = new HashSet<>();
        for (var source : sources) {
            if (types.putIfAbsent(source.name(), source) != null) duplicate.add(source.name());
            files.computeIfAbsent(source.file(), key -> new ArrayList<>()).add(source);
        }
        duplicate.forEach(types::remove);
    }
    static void enrich(Map<String, Object> document, List<ConfigLinkage.Source> sources) {
        new ConfigDefaults(sources).apply(document);
    }
    private void apply(Map<String, Object> document) {
        for (Map<String, Object> node : maps(document.get("nodes"))) {
            if (!"config".equals(node.get("kind"))) continue;
            List<Map<String, Object>> candidates = new ArrayList<>();
            for (var declaration : maps(node.get("declarations"))) {
                for (var source : files.getOrDefault(declaration.get("file").toString(), List.of())) {
                    for (FieldDeclaration field : source.ast().getFields()) {
                        if (!sameRange(field, declaration) || field.getAnnotations().stream().anyMatch(a -> CallChainAnalyzer.annotationMatches(a, "org.springframework.beans.factory.annotation.Value"))) continue;
                        for (VariableDeclarator variable : field.getVariables()) {
                            String key = node.get("key").toString();
                            String suffix = ConfigLinkage.kebab(variable.getNameAsString());
                            if (!(key.equals(suffix) || key.endsWith("." + suffix)) || variable.getInitializer().isEmpty()) continue;
                            Expression expression = variable.getInitializer().orElseThrow();
                            var result = object("expr", raw(expression));
                            Literal literal = literal(expression, source, Collections.newSetFromMap(new IdentityHashMap<>()), 0);
                            if (literal != null) result.put("value", literal.value);
                            result.put("evidence", literal != null && literal.evidence != null ? literal.evidence : evidence(source.file(), expression));
                            candidates.add(result);
                        }
                    }
                    for (AnnotationExpr annotation : source.ast().findAll(AnnotationExpr.class)) {
                        if (!sameRange(annotation, declaration) || !CallChainAnalyzer.annotationMatches(annotation, "org.springframework.beans.factory.annotation.Value")) continue;
                        Expression expression = annotation instanceof SingleMemberAnnotationExpr single ? single.getMemberValue() : null;
                        if (annotation instanceof NormalAnnotationExpr normal) for (MemberValuePair pair : normal.getPairs())
                            if (pair.getNameAsString().equals("value")) expression = pair.getValue();
                        if (!(expression instanceof StringLiteralExpr text)) continue;
                        placeholderDefaults(text.asString(), node.get("key").toString(), source.file(), annotation, candidates);
                    }
                }
            }
            // A single-valued field cannot honestly represent incompatible declaration defaults.
            if (!candidates.isEmpty() && candidates.stream().allMatch(c -> compatible(candidates.get(0), c)))
                node.put("defaultValue", candidates.get(0));
        }
    }
    private static boolean compatible(Map<String, Object> a, Map<String, Object> b) {
        return Objects.equals(a.get("expr"), b.get("expr")) && a.containsKey("value") == b.containsKey("value")
                && Objects.equals(a.get("value"), b.get("value"));
    }
    private static void placeholderDefaults(String text, String key, String file, AnnotationExpr annotation, List<Map<String, Object>> out) {
        for (int start = text.indexOf("${"); start >= 0; start = text.indexOf("${", start + 2)) {
            int depth = 1, end = start + 2, colon = -1;
            for (; end < text.length(); end++) {
                char c = text.charAt(end);
                if (c == '{') depth++;
                if (c == '}') { depth--; if (depth == 0) break; }
                if (c == ':' && depth == 1 && colon < 0) colon = end;
            }
            if (depth != 0 || colon < 0 || !text.substring(start + 2, colon).equals(key)) continue;
            String expr = text.substring(colon + 1, end);
            var value = object("expr", expr);
            if (!expr.contains("${") && !expr.contains("#{")) value.put("value", expr);
            value.put("evidence", evidence(file, annotation)); out.add(value);
        }
    }
    private Literal literal(Expression expression, ConfigLinkage.Source source, Set<VariableDeclarator> visited, int depth) {
        if (depth > 32) return null;
        if (expression instanceof EnclosedExpr enclosed) return literal(enclosed.getInner(), source, visited, depth + 1);
        if (expression instanceof StringLiteralExpr text) return new Literal(text.asString(), null);
        if (expression instanceof TextBlockLiteralExpr text) return new Literal(text.asString(), null);
        if (expression instanceof CharLiteralExpr character) return new Literal(String.valueOf(character.asChar()), null);
        if (expression instanceof BooleanLiteralExpr bool) return new Literal(bool.getValue(), null);
        if (expression instanceof NullLiteralExpr) return new Literal(null, null);
        try {
            if (expression instanceof IntegerLiteralExpr integer) return new Literal(integer.asNumber(), null);
            if (expression instanceof LongLiteralExpr integer) return new Literal(integer.asNumber(), null);
            if (expression instanceof DoubleLiteralExpr floating) {
                String number = floating.getValue().replace("_", "").replaceFirst("[fFdD]$", "");
                if (number.startsWith("0x") || number.startsWith("0X")) {
                    double value = Double.parseDouble(number);
                    return Double.isFinite(value) ? new Literal(value, null) : null;
                }
                return new Literal(new BigDecimal(number), null);
            }
            if (expression instanceof UnaryExpr unary && (unary.getOperator() == UnaryExpr.Operator.MINUS || unary.getOperator() == UnaryExpr.Operator.PLUS)) {
                Literal value = literal(unary.getExpression(), source, visited, depth + 1);
                if (value == null || !(value.value instanceof Number)) return null;
                BigDecimal number = new BigDecimal(value.value.toString());
                return new Literal(unary.getOperator() == UnaryExpr.Operator.MINUS ? number.negate() : number, value.evidence);
            }
        } catch (RuntimeException failure) { return null; }
        Constant constant = constant(expression, source);
        if (constant == null || !visited.add(constant.variable) || constant.variable.getInitializer().isEmpty()) return null;
        Literal value = literal(constant.variable.getInitializer().orElseThrow(), constant.source, visited, depth + 1);
        return value == null ? null : new Literal(value.value, value.evidence != null ? value.evidence : evidence(constant.source.file(), constant.variable));
    }
    private Constant constant(Expression expression, ConfigLinkage.Source source) {
        List<Constant> candidates = new ArrayList<>();
        if (expression instanceof NameExpr name) {
            // Lexical fields shadow imports, even when they are not constants.
            for (ConfigLinkage.Source owner = source; owner != null; owner = enclosing(owner)) {
                List<VariableDeclarator> fields = owner.ast().getFields().stream().flatMap(f -> f.getVariables().stream())
                        .filter(v -> v.getNameAsString().equals(name.getNameAsString())).toList();
                if (!fields.isEmpty()) return fields.size() == 1 ? asConstant(owner, fields.get(0)) : null;
            }
            for (ImportDeclaration imported : source.ast().findCompilationUnit().orElseThrow().getImports()) {
                if (!imported.isStatic()) continue;
                String qualified = imported.getNameAsString();
                if (imported.isAsterisk()) addConstant(candidates, types.get(qualified), name.getNameAsString());
                else if (qualified.endsWith("." + name.getNameAsString()))
                    addConstant(candidates, types.get(qualified.substring(0, qualified.lastIndexOf('.'))), name.getNameAsString());
            }
        } else if (expression instanceof FieldAccessExpr access) {
            String owner = access.getScope().toString();
            // An expression field may shadow a type/package qualifier. Do not reinterpret it as a type.
            String first = owner.split("\\.", 2)[0];
            for (var lexical = source; lexical != null; lexical = enclosing(lexical))
                if (lexical.ast().getFields().stream().flatMap(f -> f.getVariables().stream())
                        .anyMatch(v -> v.getNameAsString().equals(first))) return null;
            Set<String> names = new LinkedHashSet<>(); names.add(owner);
            String pkg = source.ast().findCompilationUnit().orElseThrow().getPackageDeclaration().map(p -> p.getNameAsString() + ".").orElse("");
            names.add(pkg + owner);
            for (ImportDeclaration imported : source.ast().findCompilationUnit().orElseThrow().getImports()) {
                if (imported.isStatic()) continue;
                if (imported.isAsterisk()) names.add(imported.getNameAsString() + "." + owner);
                else {
                    String name = imported.getNameAsString(), simple = name.substring(name.lastIndexOf('.') + 1);
                    if (owner.equals(simple) || owner.startsWith(simple + ".")) names.add(name + owner.substring(simple.length()));
                }
            }
            for (var lexical = source; lexical != null; lexical = enclosing(lexical)) names.add(lexical.name() + "." + owner);
            for (String name : names) addConstant(candidates, types.get(name), access.getNameAsString());
        }
        List<Constant> distinct = candidates.stream().distinct().toList();
        return distinct.size() == 1 ? distinct.get(0) : null;
    }
    private ConfigLinkage.Source enclosing(ConfigLinkage.Source source) {
        TypeDeclaration<?> parent = source.ast().findAncestor(TypeDeclaration.class).orElse(null);
        return sources.stream().filter(s -> s.ast() == parent).findFirst().orElse(null);
    }
    private static Constant asConstant(ConfigLinkage.Source source, VariableDeclarator variable) {
        FieldDeclaration field = (FieldDeclaration) variable.getParentNode().orElseThrow();
        boolean implicit = source.ast() instanceof ClassOrInterfaceDeclaration type && type.isInterface();
        return field.isFinal() || implicit ? new Constant(source, variable) : null;
    }
    private static void addConstant(List<Constant> out, ConfigLinkage.Source source, String name) {
        if (source == null) return;
        for (FieldDeclaration field : source.ast().getFields()) for (VariableDeclarator variable : field.getVariables())
            if (variable.getNameAsString().equals(name)) { Constant value = asConstant(source, variable); if (value != null) out.add(value); }
    }
    private static boolean sameRange(Node node, Map<String, Object> evidence) {
        return node.getBegin().map(p -> p.line == ((Number)evidence.get("startLine")).intValue()).orElse(false)
                && node.getEnd().map(p -> p.line == ((Number)evidence.get("endLine")).intValue()).orElse(false);
    }
    private static String raw(Node node) { return node.getTokenRange().map(Object::toString).orElseGet(node::toString); }
    private static Map<String, Object> evidence(String file, Node node) {
        return object("file", file, "startLine", node.getBegin().orElseThrow().line, "endLine", node.getEnd().orElseThrow().line);
    }
    @SuppressWarnings("unchecked") private static List<Map<String, Object>> maps(Object value) { return (List<Map<String, Object>>) value; }

    /** Incremental index upgrade: only authorized production Java text is read, no call graph is regenerated. */
    public static void main(String[] args) throws Exception {
        if (args.length != 3) throw new IllegalArgumentException("ConfigDefaults <old-index.json> <repo-root> <new-index.json>");
        ObjectMapper json = new ObjectMapper();
        Map<String, Object> document = json.readValue(Path.of(args[0]).toFile(), new TypeReference<>() { });
        @SuppressWarnings("unchecked") Map<String, Object> source = (Map<String, Object>) document.get("source");
        Path root = Path.of(args[1]).toRealPath();
        SortedSet<Path> paths = new TreeSet<>();
        for (Object supplied : (List<?>)source.get("sourceRoots")) {
            String relative = supplied.toString(); Path rel = Path.of(relative);
            if (rel.isAbsolute() || !relative.matches("(?:.*/)?src/main/java(?:/.*)?") || Arrays.asList(relative.split("/")).contains(".."))
                throw new IOException("Unsafe authorized source root");
            Path directory = root.resolve(rel).normalize();
            for (Path part = directory; part != null && part.startsWith(root); part = part.getParent())
                if (Files.isSymbolicLink(part)) throw new IOException("Symbolic source roots are not supported");
            Files.walkFileTree(directory, new SimpleFileVisitor<>() {
                @Override public FileVisitResult preVisitDirectory(Path path, BasicFileAttributes attrs) throws IOException {
                    if (Set.of("target", ".git", "build").contains(path.getFileName().toString())) return FileVisitResult.SKIP_SUBTREE;
                    return FileVisitResult.CONTINUE;
                }
                @Override public FileVisitResult visitFile(Path path, BasicFileAttributes attrs) throws IOException {
                    if (attrs.isSymbolicLink()) throw new IOException("Symbolic source files are not supported");
                    if (attrs.isRegularFile() && path.toString().endsWith(".java")) paths.add(path);
                    return FileVisitResult.CONTINUE;
                }
            });
        }
        List<ConfigLinkage.Source> sources = new ArrayList<>();
        JavaParser parser = new JavaParser(new ParserConfiguration().setLanguageLevel(ParserConfiguration.LanguageLevel.JAVA_21));
        for (Path path : paths) {
            ParseResult<CompilationUnit> parsed = parser.parse(path);
            if (!parsed.isSuccessful() || parsed.getResult().isEmpty()) continue;
            CompilationUnit unit = parsed.getResult().orElseThrow();
            String pkg = unit.getPackageDeclaration().map(p -> p.getNameAsString() + ".").orElse("");
            for (TypeDeclaration<?> type : unit.getTypes()) collect(sources, type, pkg + type.getNameAsString(), root.relativize(path).toString().replace('\\', '/'));
        }
        enrich(document, sources);
        document.put("schemaVersion", "0.10.1");
        @SuppressWarnings("unchecked") Map<String, Object> analyzer = (Map<String, Object>)document.get("analyzer");
        analyzer.put("version", "0.10.1");
        Path output = Path.of(args[2]); Files.createDirectories(output.toAbsolutePath().getParent());
        Path input = Path.of(args[0]);
        if (output.toAbsolutePath().normalize().equals(input.toAbsolutePath().normalize())
                || (Files.exists(output) && Files.isSameFile(output, input)))
            throw new IOException("Old index must remain unchanged");
        Files.write(output, IndexDocument.bytes(document));
    }
    private static void collect(List<ConfigLinkage.Source> sources, TypeDeclaration<?> type, String name, String file) {
        sources.add(new ConfigLinkage.Source(name, file, type, Map.of()));
        for (BodyDeclaration<?> member : type.getMembers()) if (member instanceof TypeDeclaration<?> nested)
            collect(sources, nested, name + "." + nested.getNameAsString(), file);
    }
}
