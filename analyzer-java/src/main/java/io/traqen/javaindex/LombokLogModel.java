package io.traqen.javaindex;

import com.github.javaparser.ast.CompilationUnit;
import com.github.javaparser.ast.ImportDeclaration;
import com.github.javaparser.ast.Node;
import com.github.javaparser.ast.body.*;
import com.github.javaparser.ast.expr.*;
import com.github.javaparser.ast.stmt.ExplicitConstructorInvocationStmt;
import com.github.javaparser.resolution.Context;
import com.github.javaparser.resolution.model.typesystem.ReferenceTypeImpl;
import com.github.javaparser.resolution.types.ResolvedType;
import com.github.javaparser.symbolsolver.javaparsermodel.JavaParserFactory;
import com.github.javaparser.symbolsolver.resolution.typesolvers.CombinedTypeSolver;
import java.util.*;
import java.util.function.Function;
import javax.lang.model.SourceVersion;

/**
 * Proves the type of a Lombok-generated logger field, never the validity of a method call.
 * Feed the result to the original solver: missing logger libraries, methods, incompatible
 * arguments and ambiguous overloads must still remain unresolved. This class neither
 * mutates the AST nor manufactures fields, methods, or resolved declarations.
 */
public final class LombokLogModel {
    public record Settings(String fieldName, boolean fieldIsStatic) { }

    // https://projectlombok.org/features/log : annotation identity -> generated field type.
    private static final Map<String, String> LOGGER_TYPES = Map.of(
            "lombok.extern.slf4j.Slf4j", "org.slf4j.Logger",
            "lombok.extern.slf4j.XSlf4j", "org.slf4j.ext.XLogger",
            "lombok.extern.java.Log", "java.util.logging.Logger",
            "lombok.extern.log4j.Log4j", "org.apache.log4j.Logger",
            "lombok.extern.log4j.Log4j2", "org.apache.logging.log4j.Logger",
            "lombok.extern.apachecommons.CommonsLog", "org.apache.commons.logging.Log",
            "lombok.extern.jbosslog.JBossLog", "org.jboss.logging.Logger",
            "lombok.extern.flogger.Flogger", "com.google.common.flogger.FluentLogger");
    private final CombinedTypeSolver solver;

    public LombokLogModel(CombinedTypeSolver solver) { this.solver = Objects.requireNonNull(solver); }

    /** Convenience for callers whose enclosing types all have the same settings. */
    public Optional<ResolvedType> expressionType(Expression expression, TypeDeclaration<?> lexicalOwner,
                                                  String fieldName, boolean fieldIsStatic) {
        return expressionType(expression, lexicalOwner, owner -> new Settings(fieldName, fieldIsStatic));
    }

    /**
     * Settings are requested for the actual declaring type, including lexical enclosing
     * types. A null result means invalid/unsupported configuration and forbids modeling.
     * lexicalOwner must be the expression's nearest named type, not an arbitrary subclass.
     * Anonymous-class boundaries are deliberately unsupported rather than guessed.
     */
    public Optional<ResolvedType> expressionType(Expression expression, TypeDeclaration<?> lexicalOwner,
                                                  Function<TypeDeclaration<?>, Settings> settingsForOwner) {
        Objects.requireNonNull(expression);
        Objects.requireNonNull(lexicalOwner);
        Objects.requireNonNull(settingsForOwner);
        if (expression.findAncestor(TypeDeclaration.class).orElse(null) != lexicalOwner
                || crossesAnonymousClass(expression, lexicalOwner)) return Optional.empty();
        Expression value = expression;
        while (value instanceof EnclosedExpr enclosed) value = enclosed.getInner();
        try {
            if (value instanceof NameExpr name) {
                String fieldName = name.getNameAsString();
                // Real declarations, even declarations with an unresolved type, take priority.
                if (hasValueBinding(name, fieldName)) return Optional.empty();
                for (TypeDeclaration<?> owner : lexicalTypes(lexicalOwner)) {
                    if (declaresField(owner, fieldName)) return Optional.empty();
                    Settings settings = settingsForOwner.apply(owner);
                    if (!valid(settings)) return Optional.empty();
                    Optional<String> logger = loggerTypeName(owner);
                    if (settings.fieldName().equals(fieldName) && logger.isEmpty() && hasLogAnnotation(owner)) return Optional.empty();
                    if (settings.fieldName().equals(fieldName) && logger.isPresent()) {
                        if (owner instanceof RecordDeclaration && !settings.fieldIsStatic()) return Optional.empty();
                        if (!settings.fieldIsStatic() && !hasEnclosingInstance(expression, owner)) return Optional.empty();
                        return resolveLogger(logger.get());
                    }
                    // A real inherited field can hide an enclosing type's generated field.
                    if (hasInheritedFieldOrUnknown(owner, fieldName)) return Optional.empty();
                }
            } else if (value instanceof FieldAccessExpr field) {
                return fieldAccessType(field, lexicalOwner, settingsForOwner);
            }
        } catch (RuntimeException | StackOverflowError ignored) {
            // An incomplete symbol universe is not positive evidence for a generated field.
        }
        return Optional.empty();
    }

    private Optional<ResolvedType> fieldAccessType(FieldAccessExpr field, TypeDeclaration<?> lexicalOwner,
                                                    Function<TypeDeclaration<?>, Settings> settingsForOwner) {
        Expression scope = field.getScope();
        while (scope instanceof EnclosedExpr enclosed) scope = enclosed.getInner();
        TypeDeclaration<?> target = null;
        boolean classAccess = false;
        if (scope instanceof ThisExpr self) {
            if (self.getTypeName().isEmpty()) target = lexicalOwner;
            else {
                String resolved = resolvedTypeName(self, self.getTypeName().orElseThrow().asString());
                for (TypeDeclaration<?> owner : lexicalTypes(lexicalOwner))
                    if (qualifiedName(owner).equals(resolved)) { target = owner; break; }
            }
            if (target == null || !hasEnclosingInstance(field, target)) return Optional.empty();
        } else {
            // First distinguish a value from a type name: a variable called Owner is not Owner.class.
            String text = scope.toString();
            String rootName = text.split("\\.", 2)[0];
            boolean simpleQualifiedName = text.matches("[\\p{javaJavaIdentifierStart}][\\p{javaJavaIdentifierPart}]*(?:\\.[\\p{javaJavaIdentifierStart}][\\p{javaJavaIdentifierPart}]*)*");
            String resolved = null;
            if (simpleQualifiedName && !hasValueBinding(scope, rootName)) {
                resolved = resolvedTypeName(scope, text);
                classAccess = resolved != null;
            }
            if (!classAccess) {
                ResolvedType type = scope.calculateResolvedType();
                if (!type.isReferenceType()) return Optional.empty();
                resolved = type.asReferenceType().getQualifiedName();
            }
            for (TypeDeclaration<?> owner : lexicalTypes(lexicalOwner))
                if (qualifiedName(owner).equals(resolved)) { target = owner; break; }
        }
        // A private generated logger is not inherited by an ordinary subclass. Only a
        // positively identified lexical owner (same Java nest) is a supported target.
        if (target == null || declaresField(target, field.getNameAsString())) return Optional.empty();
        Settings settings = settingsForOwner.apply(target);
        if (!valid(settings) || !settings.fieldName().equals(field.getNameAsString())
                || (classAccess && !settings.fieldIsStatic())) return Optional.empty();
        if (target instanceof RecordDeclaration && !settings.fieldIsStatic()) return Optional.empty();
        return loggerTypeName(target).flatMap(this::resolveLogger);
    }

    private Optional<ResolvedType> resolveLogger(String name) {
        var result = solver.tryToSolveType(name);
        return result.isSolved() ? Optional.of(new ReferenceTypeImpl(result.getCorrespondingDeclaration())) : Optional.empty();
    }

    /** Logger identity is independent of library availability, useful for conflict diagnostics. */
    public static Optional<String> loggerTypeName(TypeDeclaration<?> owner) {
        if (owner instanceof AnnotationDeclaration
                || owner instanceof ClassOrInterfaceDeclaration c && c.isInterface()) return Optional.empty();
        List<String> matches = new ArrayList<>();
        for (AnnotationExpr annotation : owner.getAnnotations()) {
            for (Map.Entry<String, String> mapping : LOGGER_TYPES.entrySet())
                if (annotationMatches(annotation, mapping.getKey())) matches.add(mapping.getValue());
            if (annotationMatches(annotation, "lombok.CustomLog")) return Optional.empty();
        }
        return matches.size() == 1 ? Optional.of(matches.get(0)) : Optional.empty();
    }

    private static boolean hasLogAnnotation(TypeDeclaration<?> owner) {
        return owner.getAnnotations().stream().anyMatch(annotation -> annotationMatches(annotation, "lombok.CustomLog")
                || LOGGER_TYPES.keySet().stream().anyMatch(name -> annotationMatches(annotation, name)));
    }

    /** An existing field prevents Lombok generation, regardless of its visibility/type. */
    public static boolean declaresField(TypeDeclaration<?> owner, String name) {
        if (owner.getFields().stream().flatMap(f -> f.getVariables().stream()).anyMatch(v -> v.getNameAsString().equals(name))) return true;
        if (owner instanceof RecordDeclaration record && record.getParameters().stream().anyMatch(p -> p.getNameAsString().equals(name))) return true;
        return owner instanceof EnumDeclaration enumeration && enumeration.getEntries().stream().anyMatch(e -> e.getNameAsString().equals(name));
    }

    /** Library-family evidence only; callers should apply it to a proven modeled call. */
    public static boolean isLoggingLibraryType(String qualifiedName) {
        return List.of("org.slf4j.", "java.util.logging.", "org.apache.log4j.", "org.apache.logging.log4j.",
                "org.apache.commons.logging.", "org.jboss.logging.", "com.google.common.flogger.")
                .stream().anyMatch(qualifiedName::startsWith);
    }

    private static boolean valid(Settings settings) {
        return settings != null && settings.fieldName() != null
                && SourceVersion.isIdentifier(settings.fieldName()) && !SourceVersion.isKeyword(settings.fieldName())
                && !settings.fieldName().equals("_");
    }

    private boolean hasValueBinding(Expression expression, String name) {
        Context context = JavaParserFactory.getContext(expression, solver);
        // These queries inspect declarations without needing their types to resolve;
        // importantly this covers unknown-typed lambda/catch/loop/ordinary parameters.
        if (context.localVariableDeclarationInScope(name).isPresent()
                || context.parameterDeclarationInScope(name).isPresent()
                || context.typePatternExprInScope(name).isPresent()) return true;
        return context.solveSymbol(name).isSolved();
    }

    private String resolvedTypeName(Node location, String text) {
        var declaration = JavaParserFactory.getContext(location, solver).solveType(text);
        return declaration.isSolved() ? declaration.getCorrespondingDeclaration().getQualifiedName() : null;
    }

    private static String qualifiedName(TypeDeclaration<?> owner) {
        return owner.getFullyQualifiedName().orElseGet(() -> owner.resolve().getQualifiedName());
    }

    private static List<TypeDeclaration<?>> lexicalTypes(TypeDeclaration<?> first) {
        List<TypeDeclaration<?>> result = new ArrayList<>();
        for (Node at = first; at != null; at = at.getParentNode().orElse(null))
            if (at instanceof TypeDeclaration<?> type) result.add(type);
        return result;
    }

    private static boolean crossesAnonymousClass(Node expression, TypeDeclaration<?> owner) {
        for (Node at = expression; at != owner; at = at.getParentNode().orElse(null)) {
            if (at == null || at instanceof ObjectCreationExpr creation && creation.getAnonymousClassBody().isPresent()) return true;
            if (at instanceof EnumConstantDeclaration constant && !constant.getClassBody().isEmpty()) return true;
        }
        return false;
    }

    private static boolean hasEnclosingInstance(Node expression, TypeDeclaration<?> owner) {
        for (Node at = expression; at != null; at = at.getParentNode().orElse(null)) {
            if (at == owner) return true;
            if (at instanceof MethodDeclaration method && method.isStatic()
                    || at instanceof FieldDeclaration field && field.isStatic()
                    || at instanceof InitializerDeclaration initializer && initializer.isStatic()
                    || at instanceof ExplicitConstructorInvocationStmt) return false;
            if (at instanceof TypeDeclaration<?> type && (type.isStatic()
                    || type instanceof EnumDeclaration || type instanceof RecordDeclaration
                    || type instanceof ClassOrInterfaceDeclaration c && c.isInterface()
                    || type.getParentNode().orElse(null) instanceof ClassOrInterfaceDeclaration parent && parent.isInterface())) return false;
        }
        return false;
    }

    private static boolean hasInheritedFieldOrUnknown(TypeDeclaration<?> owner, String name) {
        if (owner instanceof ClassOrInterfaceDeclaration c && c.getExtendedTypes().isEmpty() && c.getImplementedTypes().isEmpty()) return false;
        try { return owner.resolve().getAllFields().stream().anyMatch(f -> f.getName().equals(name)); }
        catch (RuntimeException | StackOverflowError ignored) { return true; }
    }

    /** No simple-name or wildcard-import guessing, including when the Lombok jar is absent. */
    private static boolean annotationMatches(AnnotationExpr annotation, String expected) {
        String written = annotation.getNameAsString();
        String simple = expected.substring(expected.lastIndexOf('.') + 1);
        if (!written.equals(expected) && !written.equals(simple)) return false;
        try { return annotation.resolve().getQualifiedName().equals(expected); }
        catch (RuntimeException | StackOverflowError ignored) {
            Optional<CompilationUnit> found = annotation.findCompilationUnit();
            if (found.isEmpty()) return false;
            CompilationUnit unit = found.get();
            String root = written.contains(".") ? written.substring(0, written.indexOf('.')) : simple;
            if (unit.findAll(TypeDeclaration.class).stream().anyMatch(t -> t.getNameAsString().equals(root))) return false;
            List<ImportDeclaration> imports = unit.getImports().stream()
                    .filter(i -> !i.isAsterisk() && i.getName().getIdentifier().equals(root)).toList();
            if (written.equals(expected)) return imports.isEmpty();
            return imports.size() == 1 && !imports.get(0).isStatic() && imports.get(0).getNameAsString().equals(expected);
        }
    }
}
