package io.traqen.javaindex;

import com.github.javaparser.ast.*;
import com.github.javaparser.ast.body.*;
import com.github.javaparser.ast.expr.*;
import com.github.javaparser.ast.stmt.IfStmt;
import com.github.javaparser.resolution.types.ResolvedType;
import java.io.IOException;
import java.nio.file.*;
import java.util.*;
import java.util.regex.*;
import static io.traqen.javaindex.IndexDocument.object;

/** Syntax-only MyBatis/MyBatis-Plus adaptation, invoked after the old resolver has finished. */
final class MyBatisDataOperationAdapter implements DataOperationAdapter {
    private static final String BASE = "com.baomidou.mybatisplus.core.mapper.BaseMapper";
    private static final String ANN = "com.baomidou.mybatisplus.annotation.";
    private static final Map<String, String> OPS = Map.ofEntries(Map.entry("eq", "="), Map.entry("ne", "!="),
            Map.entry("gt", ">"), Map.entry("ge", ">="), Map.entry("lt", "<"), Map.entry("le", "<="),
            Map.entry("in", "in"), Map.entry("notIn", "not in"), Map.entry("like", "like"),
            Map.entry("notLike", "not like"), Map.entry("between", "between"), Map.entry("notBetween", "not between"),
            Map.entry("isNull", "is null"), Map.entry("isNotNull", "is not null"));
    private final Map<String, List<XmlSql>> xml = new TreeMap<>();
    private boolean xmlLoaded;
    private record Column(String column, String field) { }
    private record XmlSql(String text, String verb, Map<String, Object> evidence) { }
    @Override public String name() { return "mybatis-plus"; }

    @Override public Optional<Operation> operation(Context context, Access access, boolean declared) {
        String methodName = access.call().getNameAsString();
        String verb = verb(methodName);
        List<String> params = signature(access);
        String id = declared ? access.caller() : "dataop:" + access.owner() + "#" + methodName + "(" + String.join(",", params) + ")";
        Map<String, Object> at = evidence(access.file(), declared ? access.method() : access.call());
        Fact fact = new Fact(verb, access.operation(), access.table(), access.entity(), declared ? "declared-wrapper" : "inherited", at);
        Map<String, Column> columns = columns(context, access.entity(), new HashSet<>());
        if (verb.equals("unknown")) fact.unknown("Unrecognized data operation: " + methodName);
        if (!access.candidates().isEmpty()) fact.unknown("Overload unresolved; table/operation only");
        if (declared) parseInvocation(fact, context, access, columns, false);
        else parseInherited(fact, context, access);
        if (declared && access.call().findAncestor(IfStmt.class).isPresent()) fact.unknown("Data operation is conditional");
        Map<String, Object> json = fact.json();
        Map<String, Object> node = declared ? null : object("id", id, "kind", "data_operation", "owner", access.owner(),
                "name", methodName, "declared", false, "provider", access.declaration() == null ? provider(access.candidates())
                        : access.declaration().declaringType().getQualifiedName(), "adapter", name(), "paramTypes", params,
                "evidence", at, "dataOperation", json);
        return Optional.of(new Operation(id, node, json));
    }

    @Override public Optional<Map<String, Object>> declaration(Context context, Source source, MethodDeclaration method, String entity, String table) {
        List<MethodCallExpr> statements = method.findAll(MethodCallExpr.class).stream()
                .filter(call -> !verb(call.getNameAsString()).equals("unknown"))
                .filter(call -> call.getScope().isEmpty() || call.getScope().get().isThisExpr()).toList();
        if (statements.size() == 1) {
            MethodCallExpr call = statements.get(0);
            String operation = Set.of("select", "count", "exists").contains(verb(call.getNameAsString())) ? "read" : "write";
            var access = new Access("", source.name(), entity, table, operation, source.file(), method, call, null, List.of());
            Map<String, Object> fact = operation(context, access, true).orElseThrow().fact();
            fact.put("conditionsComplete", false);
            SortedSet<String> reasons = new TreeSet<>();
            if (fact.get("unresolved") instanceof List<?> values) for (Object value : values) reasons.add((String) value);
            reasons.add("Declaration syntax only; historical resolver proved no access edge");
            fact.put("unresolved", new ArrayList<>(reasons));
            return Optional.of(fact);
        }
        String verb = verb(method.getNameAsString());
        Fact fact = new Fact(verb, Set.of("select", "count", "exists").contains(verb) ? "read" : verb.equals("unknown") ? "unknown" : "write",
                table, entity, "derived-name", evidence(source.file(), method));
        fact.unknown(statements.isEmpty() ? "No proven data-operation statement" : "Multiple data-operation statements; conditions cannot be flattened");
        return Optional.of(fact.json());
    }

    private static String provider(List<String> candidates) {
        SortedSet<String> owners = new TreeSet<>();
        for (String candidate : candidates) owners.add(candidate.substring(0, candidate.indexOf('#')));
        return owners.size() == 1 ? owners.first() : BASE;
    }

    private static List<String> signature(Access access) {
        List<String> result = new ArrayList<>();
        if (access.declaration() == null) {
            // A proof of table access is not a selected overload. Explicit placeholders are stable
            // by invocation arity, independent of unstable/incomplete argument type inference.
            for (int i = 0; i < access.call().getArguments().size(); i++) result.add("?");
            return result;
        }
        for (int i = 0; i < access.declaration().getNumberOfParams(); i++) {
            try {
                ResolvedType type = access.declaration().getParam(i).getType();
                String erased = erase(type, access.entity());
                if (access.declaration().getParam(i).isVariadic() && !erased.endsWith("[]")) erased += "[]";
                result.add(erased);
            } catch (RuntimeException | StackOverflowError failure) { result.add("?"); }
        }
        return result;
    }
    private static String erase(ResolvedType type, String entity) {
        if (type.isArray()) return erase(type.asArrayType().getComponentType(), entity) + "[]";
        if (type.isTypeVariable()) {
            var parameter = type.asTypeVariable().asTypeParameter();
            if (parameter.declaredOnType() && parameter.getName().equals("T")) return entity;
            for (var bound : parameter.getBounds()) if (bound.isExtends()) {
                ResolvedType typeBound = bound.getType();
                if (!typeBound.isTypeVariable()) return erase(typeBound, entity);
            }
            return "java.lang.Object";
        }
        if (type.isReferenceType()) return type.asReferenceType().getQualifiedName();
        return type.describe();
    }

    private void parseInherited(Fact fact, Context context, Access access) {
        String method = access.call().getNameAsString();
        int arity = access.declaration() == null ? access.call().getArguments().size() : access.declaration().getNumberOfParams();
        String parameter = arity == 0 ? "" : value(access, 0, true);
        if (method.endsWith("ById") || method.equals("selectByIds") || method.equals("selectBatchIds") || method.equals("deleteByIds") || method.equals("deleteBatchIds")) {
            Optional<Column> primary = primary(context, access.entity(), new HashSet<>());
            if (primary.isPresent()) fact.conditions.add(condition(primary.get(), method.endsWith("Ids") ? "in" : "=",
                    method.startsWith("update") ? parameter + "." + primary.get().field() : parameter, false));
            else fact.unknown("Entity primary key is not established");
        }
        if (arity > 0 && Set.of("insert", "update", "upsert").contains(fact.verb))
            fact.set.add(object("entity", true, "param", parameter));
        boolean wrapper = false;
        if (access.declaration() != null) for (int i = 0; i < arity; i++) try {
            String type = access.declaration().getParam(i).getType().describe();
            if (type.contains("Wrapper")) { wrapper = true; fact.unknown("External Wrapper; conditions depend on caller"); }
            if (type.contains("SFunction")) fact.unknown("Field/value shorthand depends on caller arguments");
        } catch (RuntimeException | StackOverflowError failure) { fact.unknown("Parameter type unresolved"); }
        if (!wrapper && arity > 0 && !method.endsWith("ById") && !method.endsWith("Ids")
                && !Set.of("insert", "insertBatch", "insertBatchSomeColumn").contains(method))
            fact.unknown("Arguments are not modeled for " + method);
        if (method.contains("Page")) fact.unknown("Pagination/order may depend on external page arguments");
    }

    private void parseInvocation(Fact fact, Context context, Access access, Map<String, Column> columns, boolean inherited) {
        var args = access.call().getArguments();
        String method = access.call().getNameAsString();
        String parameter = args.isEmpty() ? "" : value(access, 0, inherited);
        if (method.endsWith("ById") || method.equals("selectByIds") || method.equals("selectBatchIds") || method.equals("deleteByIds") || method.equals("deleteBatchIds")) {
            Optional<Column> primary = primary(context, access.entity(), new HashSet<>());
            if (primary.isPresent()) {
                String op = method.endsWith("Ids") ? "in" : "=";
                String param = method.startsWith("update") ? parameter + "." + primary.get().field() : parameter;
                fact.conditions.add(condition(primary.get(), op, param, false));
            } else fact.unknown("Entity primary key is not established");
        }
        if (fact.verb.equals("insert") || fact.verb.equals("upsert") || fact.verb.equals("update")) {
            if (!args.isEmpty() && !args.get(0).isNullLiteralExpr()) fact.set.add(object("entity", true, "param", parameter));
        }
        boolean paired = !args.isEmpty() && (args.get(0) instanceof MethodReferenceExpr || args.get(0) instanceof StringLiteralExpr);
        if (paired && !method.endsWith("ById")) {
            for (int i = 0; i < args.size(); i += 2) {
                Column column = column(args.get(i), context, access.entity(), columns);
                if (column == null || i + 1 >= args.size()) { fact.unknown("Unrecognized field/value shorthand"); break; }
                String op = "=";
                if (access.declaration() != null) try {
                    String type = access.declaration().getParam(i + 1).getType().describe();
                    if (type.contains("Collection") || type.contains("List") || type.contains("Set")) op = "in";
                } catch (RuntimeException ignored) { fact.unknown("Shorthand parameter type unresolved"); }
                if (inherited) fact.unknown("Field/value shorthand depends on caller arguments");
                else fact.conditions.add(condition(column, op, args.get(i + 1).toString(), false));
            }
        }
        boolean wrapper = false;
        for (int i = 0; i < args.size(); i++) {
            Expression arg = args.get(i);
            String type = "";
            if (access.declaration() != null && i < access.declaration().getNumberOfParams()) try {
                type = access.declaration().getParam(i).getType().describe();
            } catch (RuntimeException ignored) { }
            boolean looksWrapper = type.contains("Wrapper") || arg.toString().contains("Wrapper")
                    || arg instanceof MethodCallExpr && arg.findAll(MethodReferenceExpr.class).size() > 0;
            if (!looksWrapper || paired) continue;
            wrapper = true;
            if (arg.isNullLiteralExpr()) continue;
            if (inherited) fact.unknown("External Wrapper; conditions depend on caller");
            else parseWrapper(fact, arg, context, access.entity(), columns);
        }
        if (!paired && !wrapper && !method.endsWith("ById") && !method.endsWith("Ids") && !args.isEmpty()
                && !Set.of("insert", "insertBatch", "insertBatchSomeColumn").contains(method))
            fact.unknown("Unrecognized arguments to " + method);
        if (method.contains("Page")) fact.unknown("Pagination/order may depend on external page arguments");
    }
    private static String value(Access access, int index, boolean formal) {
        if (formal && access.declaration() != null && index < access.declaration().getNumberOfParams())
            return formalParameterName(access.declaration().getParam(index).getName(), index);
        return formal ? "arg" + index : access.call().getArgument(index).toString();
    }
    static String formalParameterName(String name, int index) {
        // Classfile declarations need not retain parameter names. Never borrow a caller's value.
        return name == null || name.isBlank() ? "arg" + index : name;
    }

    private void parseWrapper(Fact fact, Expression expression, Context context, String entity, Map<String, Column> columns) {
        if (expression instanceof EnclosedExpr enclosed) { parseWrapper(fact, enclosed.getInner(), context, entity, columns); return; }
        if (expression instanceof ObjectCreationExpr creation) {
            if (!knownWrapper(context, creation)) fact.unknown("Unrecognized Wrapper type: " + creation.getType().getNameAsString());
            if (!creation.getArguments().isEmpty()) fact.unknown("Wrapper constructor arguments are not modeled");
            return;
        }
        if (!(expression instanceof MethodCallExpr call)) { fact.unknown("External or mutable Wrapper: " + expression); return; }
        if (call.getScope().isPresent()) parseWrapper(fact, call.getScope().get(), context, entity, columns);
        else fact.unknown("Wrapper chain has no established construction");
        String method = call.getNameAsString();
        boolean optional = method.endsWith("IfPresent");
        String base = optional ? method.substring(0, method.length() - "IfPresent".length()) : method;
        if (optional) fact.unknown("Optional condition: " + method);
        var args = call.getArguments();
        String op = OPS.get(base);
        if (op != null || base.equals("set")) {
            int index = !args.isEmpty() && column(args.get(0), context, entity, columns) != null ? 0 : 1;
            if (index == 1) { optional = true; fact.unknown("Dynamic condition flag: " + method); }
            if (args.size() <= index) { fact.unknown("Unrecognized arguments: " + method); return; }
            Column column = column(args.get(index), context, entity, columns);
            if (column == null) { fact.unknown("Unresolved column: " + args.get(index)); return; }
            List<String> values = new ArrayList<>();
            for (int i = index + 1; i < args.size(); i++) values.add(args.get(i).toString());
            if (base.equals("set")) {
                Map<String, Object> set = object("column", column.column(), "field", column.field());
                if (!values.isEmpty()) set.put("param", String.join(", ", values));
                if (optional) set.put("optional", true);
                fact.set.add(set);
            } else fact.conditions.add(condition(column, op, values.isEmpty() ? null : String.join(", ", values), optional));
        } else if (base.equals("orderByAsc") || base.equals("orderByDesc")) {
            for (Expression arg : args) {
                Column column = column(arg, context, entity, columns);
                if (column == null) { fact.unknown("Unresolved ordering: " + arg); continue; }
                fact.order.add(object("column", column.column(), "field", column.field(), "direction", base.equals("orderByAsc") ? "asc" : "desc"));
            }
        } else if (base.equals("last") && args.size() == 1 && args.get(0) instanceof StringLiteralExpr literal
                && literal.asString().matches("(?is)\\s*limit\\s+\\d+\\s*")) {
            fact.limit = literal.asString().replaceFirst("(?is)^\\s*limit\\s+", "").trim();
            // This is a real fragment, not a full SQL statement; never put it in sql.
        } else fact.unknown("Unrecognized Wrapper chain method: " + method);
    }
    private static boolean knownWrapper(Context context, ObjectCreationExpr creation) {
        String name = creation.getType().getNameWithScope();
        Set<String> supported = Set.of("com.baomidou.mybatisplus.core.conditions.query.QueryWrapper",
                "com.baomidou.mybatisplus.core.conditions.query.LambdaQueryWrapper", "com.baomidou.mybatisplus.core.conditions.update.UpdateWrapper",
                "com.baomidou.mybatisplus.core.conditions.update.LambdaUpdateWrapper");
        String qualified = qualify(context, creation, name);
        if (supported.contains(qualified)) return true;
        // A project extension must have a source ancestor chain to a supported Wrapper.
        return wrapperAncestor(context, qualified, supported, new HashSet<>());
    }
    private static boolean wrapperAncestor(Context context, String name, Set<String> supported, Set<String> seen) {
        if (supported.contains(name)) return true;
        Source source = context.sources().get(name);
        if (source == null || !seen.add(name) || !(source.ast() instanceof ClassOrInterfaceDeclaration declaration)) return false;
        return declaration.getExtendedTypes().stream().anyMatch(parent -> wrapperAncestor(context,
                qualify(context, source.ast(), parent.getNameWithScope()), supported, seen));
    }
    private static String qualify(Context context, Node node, String name) {
        if (name.contains(".")) return name;
        CompilationUnit unit = node.findCompilationUnit().orElse(null);
        if (unit == null) return name;
        List<String> explicit = unit.getImports().stream().filter(i -> !i.isStatic() && !i.isAsterisk()
                && i.getName().getIdentifier().equals(name)).map(ImportDeclaration::getNameAsString).toList();
        if (explicit.size() == 1) return explicit.get(0);
        String local = unit.getPackageDeclaration().map(p -> p.getNameAsString() + ".").orElse("") + name;
        if (context.sources().containsKey(local)) return local;
        for (ImportDeclaration imported : unit.getImports()) if (!imported.isStatic() && imported.isAsterisk()) {
            String candidate = imported.getNameAsString() + "." + name;
            if (context.sources().containsKey(candidate) || candidate.startsWith("com.baomidou.mybatisplus.core.conditions.")) return candidate;
        }
        return name;
    }
    private static Map<String, Object> condition(Column column, String op, String value, boolean optional) {
        Map<String, Object> result = object("column", column.column());
        if (!column.field().isEmpty()) result.put("field", column.field());
        result.put("op", op);
        if (value != null) result.put("param", value);
        if (optional) result.put("optional", true);
        return result;
    }
    private static Column column(Expression expression, Context context, String entity, Map<String, Column> columns) {
        if (expression instanceof StringLiteralExpr literal && literal.asString().matches("[A-Za-z_][A-Za-z0-9_]*"))
            return columns.values().stream().filter(c -> c.column().equals(literal.asString())).findFirst().orElse(new Column(literal.asString(), ""));
        if (!(expression instanceof MethodReferenceExpr reference)) return null;
        String scoped = qualify(context, reference, reference.getScope().toString());
        if (!scoped.equals(entity)) return null;
        String method = reference.getIdentifier();
        String field = method.startsWith("get") && method.length() > 3 ? decap(method.substring(3))
                : method.startsWith("is") && method.length() > 2 ? decap(method.substring(2)) : "";
        return columns.get(field);
    }
    private static String decap(String value) {
        return value.length() > 1 && Character.isUpperCase(value.charAt(1)) ? value : Character.toLowerCase(value.charAt(0)) + value.substring(1);
    }
    private static Map<String, Column> columns(Context context, String entity, Set<String> seen) {
        Map<String, Column> result = new LinkedHashMap<>();
        Source source = context.sources().get(entity);
        if (source == null || !seen.add(entity)) return result;
        if (source.ast() instanceof ClassOrInterfaceDeclaration declaration) for (var parent : declaration.getExtendedTypes())
            result.putAll(columns(context, qualify(context, source.ast(), parent.getNameWithScope()), seen));
        for (FieldDeclaration field : source.ast().getFields()) if (!field.isStatic()) {
            Optional<AnnotationExpr> annotation = field.getAnnotations().stream().filter(a -> CallChainAnalyzer.annotationMatches(a, ANN + "TableField")
                    || CallChainAnalyzer.annotationMatches(a, ANN + "TableId")).findFirst();
            Expression value = annotation.map(a -> attribute(a, "value")).orElse(null);
            Expression exists = annotation.map(a -> attribute(a, "exist")).orElse(null);
            for (VariableDeclarator variable : field.getVariables()) {
                if (exists instanceof BooleanLiteralExpr literal && !literal.getValue()) { result.remove(variable.getNameAsString()); continue; }
                if (value != null && !(value instanceof StringLiteralExpr)) { result.remove(variable.getNameAsString()); continue; }
                String mapped = value instanceof StringLiteralExpr literal && !literal.asString().isBlank() ? literal.asString() : snake(variable.getNameAsString());
                result.put(variable.getNameAsString(), new Column(mapped, variable.getNameAsString()));
            }
        }
        return result;
    }
    private static Optional<Column> primary(Context context, String entity, Set<String> seen) {
        Source source = context.sources().get(entity);
        if (source == null || !seen.add(entity)) return Optional.empty();
        Map<String, Column> columns = columns(context, entity, new HashSet<>());
        for (FieldDeclaration field : source.ast().getFields()) if (field.getAnnotations().stream().anyMatch(a -> CallChainAnalyzer.annotationMatches(a, ANN + "TableId")))
            for (VariableDeclarator variable : field.getVariables()) if (columns.containsKey(variable.getNameAsString())) return Optional.of(columns.get(variable.getNameAsString()));
        if (columns.containsKey("id")) return Optional.of(columns.get("id"));
        if (source.ast() instanceof ClassOrInterfaceDeclaration declaration) for (var parent : declaration.getExtendedTypes()) {
            Optional<Column> found = primary(context, qualify(context, source.ast(), parent.getNameWithScope()), seen);
            if (found.isPresent()) return found;
        }
        return Optional.empty();
    }
    private static String snake(String value) {
        return value.replaceAll("([a-z0-9])([A-Z])", "$1_$2").replaceAll("([A-Z])([A-Z][a-z])", "$1_$2").toLowerCase(Locale.ROOT);
    }
    private static Expression attribute(AnnotationExpr annotation, String name) {
        if (name.equals("value") && annotation instanceof SingleMemberAnnotationExpr single) return single.getMemberValue();
        if (annotation instanceof NormalAnnotationExpr normal) return normal.getPairs().stream().filter(p -> p.getNameAsString().equals(name))
                .map(MemberValuePair::getValue).findFirst().orElse(null);
        return null;
    }
    static String verb(String name) {
        if (name.startsWith("selectCount") || name.startsWith("count")) return "count";
        if (name.startsWith("exists")) return "exists";
        if (name.startsWith("select")) return "select";
        if (name.startsWith("insertOrUpdate") || name.startsWith("upsert")) return "upsert";
        for (String verb : List.of("insert", "update", "delete")) if (name.startsWith(verb)) return verb;
        return "unknown";
    }
    static Map<String, Object> evidence(String file, Node node) {
        return object("file", file, "startLine", node.getBegin().map(p -> p.line).orElse(1), "endLine", node.getEnd().map(p -> p.line).orElse(1));
    }
    private static final class Fact {
        final String verb, operation, table, entity, style;
        final Map<String, Object> evidence;
        final List<Map<String, Object>> conditions = new ArrayList<>(), set = new ArrayList<>(), order = new ArrayList<>();
        final SortedSet<String> unresolved = new TreeSet<>();
        String limit;
        Fact(String verb, String operation, String table, String entity, String style, Map<String, Object> evidence) {
            this.verb = verb; this.operation = operation; this.table = table; this.entity = entity; this.style = style; this.evidence = evidence;
        }
        void unknown(String reason) { unresolved.add(reason); }
        Map<String, Object> json() {
            Map<String, Object> result = object("verb", verb, "operation", operation, "table", table,
                    "entity", entity, "conditions", conditions, "conditionsComplete", unresolved.isEmpty());
            if (!set.isEmpty()) result.put("set", set);
            if (!order.isEmpty()) result.put("orderBy", order);
            if (limit != null) result.put("limit", limit);
            result.put("style", style); result.put("evidence", evidence);
            if (!unresolved.isEmpty()) result.put("unresolved", new ArrayList<>(unresolved));
            return result;
        }
    }

    @Override public Optional<Map<String, Object>> declaredSql(Context context, Source source, MethodDeclaration method) {
        for (AnnotationExpr annotation : method.getAnnotations()) for (String kind : List.of("Select", "Insert", "Update", "Delete"))
            if (CallChainAnalyzer.annotationMatches(annotation, "org.apache.ibatis.annotations." + kind)) {
                Expression value = attribute(annotation, "value");
                Optional<String> text = literalSql(value, source, new HashSet<>());
                if (text.isEmpty()) return Optional.empty();
                return sqlFact(text.get(), kind.toLowerCase(Locale.ROOT), "annotation-sql", evidence(source.file(), annotation));
            }
        loadXml(context);
        List<XmlSql> matches = xml.getOrDefault(source.name() + "#" + method.getNameAsString(), List.of());
        if (matches.size() != 1) return Optional.empty();
        XmlSql statement = matches.get(0);
        return sqlFact(statement.text(), statement.verb(), "xml-sql", statement.evidence());
    }
    private static Optional<String> literalSql(Expression value, Source source, Set<String> seen) {
        if (value instanceof StringLiteralExpr literal) return Optional.of(literal.asString());
        if (value instanceof TextBlockLiteralExpr literal) return Optional.of(literal.stripIndent());
        if (value instanceof BinaryExpr binary && binary.getOperator() == BinaryExpr.Operator.PLUS) {
            var left = literalSql(binary.getLeft(), source, seen); var right = literalSql(binary.getRight(), source, seen);
            return left.isPresent() && right.isPresent() ? Optional.of(left.get() + right.get()) : Optional.empty();
        }
        if (value instanceof ArrayInitializerExpr array) {
            List<String> parts = new ArrayList<>();
            for (Expression item : array.getValues()) {
                var part = literalSql(item, source, new HashSet<>(seen)); if (part.isEmpty()) return Optional.empty(); parts.add(part.get());
            }
            return Optional.of(String.join(" ", parts)); // MyBatis annotation array semantics.
        }
        if (value instanceof NameExpr name && seen.add(name.getNameAsString()))
            for (FieldDeclaration field : source.ast().getFields()) if (field.isFinal())
                for (VariableDeclarator variable : field.getVariables()) if (variable.getNameAsString().equals(name.getNameAsString()))
                    return variable.getInitializer().flatMap(v -> literalSql(v, source, seen));
        return Optional.empty();
    }
    private static Optional<Map<String, Object>> sqlFact(String sql, String fallbackVerb, String style, Map<String, Object> evidence) {
        String verb = sql.stripLeading().matches("(?is)^select\\s+count\\s*\\(.*") ? "count" : fallbackVerb;
        String keyword = switch (fallbackVerb) { case "select", "delete" -> "from"; case "insert" -> "into"; case "update" -> "update"; default -> ""; };
        // Keywords inside string literals/comments are not table evidence. Preserve offsets.
        String structural = Pattern.compile("(?s)'(?:''|[^'])*'|/\\*.*?\\*/|--[^\\r\\n]*").matcher(sql)
                .replaceAll(match -> " ".repeat(match.group().length()));
        Matcher table = Pattern.compile("(?is)\\b" + keyword + "\\s+([`\"]?)([A-Za-z_][A-Za-z0-9_]*)\\1").matcher(structural);
        if (keyword.isEmpty() || !table.find()) return Optional.empty();
        String name = table.group(2);
        List<Map<String, Object>> conditions = new ArrayList<>();
        SortedSet<String> reasons = new TreeSet<>();
        boolean supported = !sql.matches("(?is).*\\b(join|union|intersect|with)\\b.*") && !sql.contains("${") && !sql.contains("<");
        if (structural.stripTrailing().replaceFirst(";$", "").contains(";")) supported = false;
        if (structural.substring(table.end()).stripLeading().startsWith(".")) return Optional.empty();
        if (structural.substring(table.end()).stripLeading().startsWith(",")) supported = false;
        Matcher where = Pattern.compile("(?is)\\bwhere\\s+(.+?)(?=\\border\\s+by\\b|\\blimit\\b|$)").matcher(sql);
        if (where.find()) {
            String expression = where.group(1).strip();
            for (String part : expression.split("(?i)\\s+and\\s+")) {
                Matcher condition = Pattern.compile("(?is)^\\s*([A-Za-z_][A-Za-z0-9_]*)\\s*(=|!=|<>|>=|<=|>|<|like|in)\\s*(#\\{[^}]+}|\\?|[-+]?\\d+|'[^']*')\\s*;?$").matcher(part);
                if (condition.matches()) conditions.add(object("column", condition.group(1), "op", condition.group(2).toLowerCase(Locale.ROOT), "param", condition.group(3)));
                else supported = false;
            }
        }
        List<Map<String, Object>> writes = new ArrayList<>(), ordering = new ArrayList<>();
        String scalar = "(?:#\\{[^}]+}|\\?|[-+]?\\d+|'[^']*'|null)";
        if (fallbackVerb.equals("update")) {
            Matcher assignments = Pattern.compile("(?is)\\bset\\s+(.+?)(?=\\bwhere\\b|\\border\\s+by\\b|\\blimit\\b|$)").matcher(sql);
            if (!assignments.find()) supported = false;
            else for (String part : assignments.group(1).split(",")) {
                Matcher assignment = Pattern.compile("(?is)^\\s*([A-Za-z_][A-Za-z0-9_]*)\\s*=\\s*(" + scalar + ")\\s*;?$").matcher(part);
                if (assignment.matches()) writes.add(object("column", assignment.group(1), "param", assignment.group(2)));
                else supported = false;
            }
        } else if (fallbackVerb.equals("insert")) {
            Matcher values = Pattern.compile("(?is)\\binto\\s+[A-Za-z_][A-Za-z0-9_]*\\s*\\(([^)]+)\\)\\s*values\\s*\\(([^)]+)\\)\\s*;?\\s*$").matcher(sql);
            if (!values.find()) supported = false;
            else {
                String[] names = values.group(1).split(","), params = values.group(2).split(",");
                if (names.length != params.length) supported = false;
                else for (int i = 0; i < names.length; i++) {
                    String column = names[i].trim(), param = params[i].trim();
                    if (column.matches("[A-Za-z_][A-Za-z0-9_]*") && param.matches("(?is)" + scalar))
                        writes.add(object("column", column, "param", param));
                    else supported = false;
                }
            }
        }
        Matcher order = Pattern.compile("(?is)\\border\\s+by\\s+(.+?)(?=\\blimit\\b|$)").matcher(sql);
        if (order.find()) for (String part : order.group(1).split(",")) {
            Matcher item = Pattern.compile("(?is)^\\s*([A-Za-z_][A-Za-z0-9_]*)(?:\\s+(asc|desc))?\\s*;?$").matcher(part);
            if (item.matches()) ordering.add(object("column", item.group(1), "direction", item.group(2) == null ? "asc" : item.group(2).toLowerCase(Locale.ROOT)));
            else supported = false;
        }
        Matcher limit = Pattern.compile("(?is)\\blimit\\s+(\\d+(?:\\s*,\\s*\\d+)?)\\s*;?\\s*$").matcher(sql);
        String rowLimit = limit.find() ? limit.group(1) : null;
        if (sql.matches("(?is).*\\b(group|having|returning|offset|on\\s+duplicate)\\b.*") || sql.contains("--") || sql.contains("/*")) supported = false;
        if (sql.matches("(?is).*\\blimit\\b.*") && rowLimit == null) supported = false;
        if (!supported) reasons.add("SQL contains unmodeled or dynamic clauses");
        Map<String, Object> result = object("verb", verb, "operation", Set.of("select", "count", "exists").contains(verb) ? "read" : "write",
                "table", "table:" + name, "entity", "", "conditions", conditions, "conditionsComplete", supported,
                "sql", sql, "sqlSource", object("kind", style.equals("xml-sql") ? "xml" : "annotation", "evidence", evidence),
                "style", style, "evidence", evidence);
        if (!writes.isEmpty()) result.put("set", writes);
        if (!ordering.isEmpty()) result.put("orderBy", ordering);
        if (rowLimit != null) result.put("limit", rowLimit);
        if (!reasons.isEmpty()) result.put("unresolved", new ArrayList<>(reasons));
        return Optional.of(result);
    }
    private void loadXml(Context context) {
        if (xmlLoaded) return;
        xmlLoaded = true;
        SortedSet<Path> resources = new TreeSet<>();
        for (String root : context.roots()) {
            int marker = root.indexOf("src/main/java");
            if (marker < 0) continue;
            Path directory = context.root().resolve(root.substring(0, marker) + "src/main/resources").normalize();
            if (!directory.startsWith(context.root()) || !Files.isDirectory(directory, LinkOption.NOFOLLOW_LINKS)) continue;
            try (var paths = Files.walk(directory)) {
                paths.filter(p -> Files.isRegularFile(p, LinkOption.NOFOLLOW_LINKS) && p.toString().endsWith(".xml"))
                        .filter(p -> noLinks(context.root(), p)).forEach(resources::add);
            } catch (IOException ignored) { /* Absence never becomes a guessed statement. */ }
        }
        for (Path path : resources) try {
            String text = Files.readString(path);
            // Mask comments without shifting offsets; commented statements are not SQL sources.
            String masked = Pattern.compile("(?s)<!--.*?-->").matcher(text).replaceAll(match -> match.group().replaceAll("[^\\n]", " "));
            Matcher namespace = Pattern.compile("<mapper\\s+[^>]*namespace\\s*=\\s*['\"]([^'\"]+)['\"]").matcher(masked);
            if (!namespace.find() || !context.sources().containsKey(namespace.group(1))) continue;
            String owner = namespace.group(1);
            Matcher statements = Pattern.compile("(?is)<(select|insert|update|delete)\\b([^>]*)>(.*?)</\\1\\s*>").matcher(masked);
            while (statements.find()) {
                Matcher id = Pattern.compile("\\bid\\s*=\\s*['\"]([^'\"]+)['\"]").matcher(statements.group(2));
                if (!id.find()) continue;
                int start = 1 + (int) text.substring(0, statements.start()).chars().filter(c -> c == '\n').count();
                int end = start + (int) statements.group().chars().filter(c -> c == '\n').count();
                String file = context.root().relativize(path).toString().replace('\\', '/');
                xml.computeIfAbsent(owner + "#" + id.group(1), ignored -> new ArrayList<>()).add(new XmlSql(text.substring(statements.start(3), statements.end(3)),
                        statements.group(1).toLowerCase(Locale.ROOT), object("file", file, "startLine", start, "endLine", end)));
            }
        } catch (IOException ignored) { }
    }
    private static boolean noLinks(Path root, Path path) {
        for (Path at = path; at != null && at.startsWith(root); at = at.getParent()) if (Files.isSymbolicLink(at)) return false;
        return true;
    }
}
