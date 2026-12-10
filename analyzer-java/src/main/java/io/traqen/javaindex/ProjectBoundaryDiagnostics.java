package io.traqen.javaindex;

import com.github.javaparser.ast.ImportDeclaration;
import com.github.javaparser.ast.body.*;
import com.github.javaparser.ast.expr.AnnotationExpr;
import com.github.javaparser.ast.type.ClassOrInterfaceType;
import java.util.*;
import static io.traqen.javaindex.IndexDocument.object;

/** Syntax-only limitations, AFTER inference. A missing source is not proof of generated code. */
final class ProjectBoundaryDiagnostics {
    static final String CONTROLLER_PARENT = "CONTROLLER_PARENT_UNRESOLVED";
    static final String CONTROLLER_MESSAGE = "控制器父接口/父类不在本次可分析源码中；继承路由可能来自构建生成代码或外部依赖，静态分析无法识别其路由。";
    static final String XML_SQL = "XML_SQL_NOT_PARSED";
    static final String XML_MESSAGE = "该工程使用 XML Mapper，SQL 暂不解析，表关系缺失。";
    private static final Set<String> CONTROLLERS = Set.of("org.springframework.web.bind.annotation.RestController", "org.springframework.stereotype.Controller");
    private ProjectBoundaryDiagnostics() { }

    static void controllers(Map<String, Object> document, Map<String, DataOperationAdapter.Source> sources,
                            Set<String> uncertainNames) {
        List<Map<String, Object>> extra = new ArrayList<>();
        Set<String> failedFiles = new HashSet<>();
        for (var d : StaticSourceFacts.maps(document.get("diagnostics"))) if ("JAVA_PARSE_ERROR".equals(d.get("code"))) {
            String file = String.valueOf(StaticSourceFacts.map(d.get("evidence")).get("file"));
            String leaf = file.substring(file.lastIndexOf('/') + 1);
            if (leaf.endsWith(".java")) failedFiles.add(leaf.substring(0, leaf.length() - 5));
        }
        for (var source : new TreeMap<>(sources).values()) {
            if (!(source.ast() instanceof ClassOrInterfaceDeclaration type) || type.isInterface()
                    || !controller(type, sources.keySet())) continue;
            List<ClassOrInterfaceType> parents = new ArrayList<>(type.getExtendedTypes());
            parents.addAll(type.getImplementedTypes());
            for (var parent : parents) if (missing(source, parent, sources.keySet(), uncertainNames, failedFiles))
                extra.add(object("code", CONTROLLER_PARENT, "message", CONTROLLER_MESSAGE,
                        "evidence", StaticSourceFacts.evidence(source.file(), parent)));
        }
        add(document, extra);
    }

    private static boolean controller(TypeDeclaration<?> type, Set<String> known) {
        var unit = type.findCompilationUnit().orElseThrow();
        String pkg = unit.getPackageDeclaration().map(p -> p.getNameAsString() + ".").orElse("");
        for (AnnotationExpr a : type.getAnnotations()) for (String fqn : CONTROLLERS) {
            if (a.getNameAsString().equals(fqn)) return true;
            String simple = fqn.substring(fqn.lastIndexOf('.') + 1);
            if (!a.getNameAsString().equals(simple)) continue;
            if (unit.findAll(TypeDeclaration.class).stream().anyMatch(t -> t.getNameAsString().equals(simple))) continue;
            List<String> exact = unit.getImports().stream().filter(i -> !i.isAsterisk() && !i.isStatic()
                    && i.getName().getIdentifier().equals(simple)).map(ImportDeclaration::getNameAsString).distinct().toList();
            if (!exact.isEmpty()) { if (exact.equals(List.of(fqn))) return true; continue; }
            if (known.contains(pkg + simple)) continue;
            List<String> wildcards = unit.getImports().stream().filter(i -> i.isAsterisk() && !i.isStatic())
                    .map(ImportDeclaration::getNameAsString).distinct().toList();
            // Several uninspected wildcard packages cannot establish an annotation identity.
            if (wildcards.equals(List.of(fqn.substring(0, fqn.lastIndexOf('.'))))) return true;
        }
        return false;
    }

    private static boolean missing(DataOperationAdapter.Source source, ClassOrInterfaceType parent,
                                   Set<String> known, Set<String> uncertain, Set<String> failedFiles) {
        String raw = parent.getNameWithScope();
        String first = raw.split("\\.", 2)[0];
        String last = parent.getNameAsString();
        if (failedFiles.contains(first) || failedFiles.contains(last)) return false;
        for (var node = source.ast(); node != null;) {
            if (node instanceof ClassOrInterfaceDeclaration c && c.getTypeParameters().stream().anyMatch(p -> p.getNameAsString().equals(first))) return false;
            var next = node.findAncestor(TypeDeclaration.class);
            node = next.isPresent() ? next.get() : null;
        }
        if (known.contains(raw) || uncertain.contains(raw)) return false;
        var unit = source.ast().findCompilationUnit().orElseThrow();
        String pkg = unit.getPackageDeclaration().map(p -> p.getNameAsString() + ".").orElse("");
        List<String> exact = unit.getImports().stream().filter(i -> !i.isAsterisk()
                && i.getName().getIdentifier().equals(first)).map(i -> i.getNameAsString() + raw.substring(first.length())).distinct().toList();
        if (exact.size() > 1) return false;
        if (exact.size() == 1) return absent(exact.get(0), known, uncertain);
        // A qualified package name is not inferred from a mere *Api suffix.
        if (raw.contains(".") && Character.isLowerCase(first.codePointAt(0))) return absent(raw, known, uncertain);
        String lexical = source.name();
        while (!lexical.isEmpty()) {
            String name = lexical + "." + raw;
            if (known.contains(name) || uncertain.contains(name)) return false;
            int dot = lexical.lastIndexOf('.');
            if (dot < 0) break;
            lexical = lexical.substring(0, dot);
        }
        if (known.contains(pkg + raw) || uncertain.contains(pkg + raw)) return false;
        List<String> wildcardMatches = unit.getImports().stream().filter(i -> !i.isStatic() && i.isAsterisk())
                .map(i -> i.getNameAsString() + "." + raw).filter(n -> known.contains(n) || uncertain.contains(n)).distinct().toList();
        if (!wildcardMatches.isEmpty()) return false;
        // With several unknown wildcard packages, preserve ambiguity instead of asserting absence.
        long wildcardCount = unit.getImports().stream().filter(i -> !i.isStatic() && i.isAsterisk()).count();
        if (wildcardCount > 1) return false;
        return !Set.of("Object", "Serializable", "Cloneable", "Comparable").contains(raw);
    }
    private static boolean absent(String name, Set<String> known, Set<String> uncertain) {
        return !name.startsWith("java.") && !name.startsWith("javax.") && !name.startsWith("jakarta.")
                && !known.contains(name) && !uncertain.contains(name);
    }

    static void add(Map<String, Object> document, List<Map<String, Object>> extra) {
        if (extra.isEmpty()) return;
        List<Map<String, Object>> diagnostics = new ArrayList<>(StaticSourceFacts.maps(document.get("diagnostics")));
        for (var item : extra) if (!diagnostics.contains(item)) diagnostics.add(item);
        diagnostics.sort(Comparator.comparing(d -> IndexDocument.evidenceKey(StaticSourceFacts.map(d.get("evidence")))
                + "\u0000" + d.get("code") + "\u0000" + d.get("message")));
        document.put("diagnostics", diagnostics);
    }
}
