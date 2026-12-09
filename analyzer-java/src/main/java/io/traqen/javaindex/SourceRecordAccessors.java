package io.traqen.javaindex;

import com.github.javaparser.ast.body.MethodDeclaration;
import com.github.javaparser.ast.body.RecordDeclaration;
import com.github.javaparser.ast.type.Type;
import com.github.javaparser.resolution.declarations.ResolvedMethodDeclaration;
import java.util.List;
import java.util.Optional;

/**
 * Canonical source declaration for JavaParser's implicit/explicit record-accessor aliases.
 *
 * JavaParser 3.26.3 includes both wrappers even when the record explicitly declares
 * its accessor. Resolution deduplicates equal signatures in identity-HashSet order.
 * Java semantics instead give the explicit accessor precedence (JLS 8.10.3).
 * This joins only that already-existing declaration, never a generated method or
 * an arbitrary name/arity match. The caller must still enforce source ownership,
 * exact declaration location, duplicate symbols and test-source boundaries.
 */
final class SourceRecordAccessors {
    private SourceRecordAccessors() { }

    static Optional<MethodDeclaration> explicit(ResolvedMethodDeclaration resolved, RecordDeclaration record) {
        if (resolved.isStatic() || resolved.isAbstract() || resolved.getNumberOfParams() != 0
                || !record.getFullyQualifiedName().orElse("").equals(resolved.declaringType().getQualifiedName()))
            return Optional.empty();
        var components = record.getParameters().stream()
                .filter(p -> p.getNameAsString().equals(resolved.getName())).toList();
        if (components.size() != 1) return Optional.empty();
        List<MethodDeclaration> declarations = record.getMethodsByName(resolved.getName()).stream()
                .filter(m -> m.getParameters().isEmpty()).toList();
        // Do not hide duplicate/invalid explicit declarations by filtering them away.
        if (declarations.size() != 1) return Optional.empty();
        MethodDeclaration method = declarations.get(0);
        if (!method.isPublic() || method.isStatic() || method.isAbstract() || method.getBody().isEmpty()
                || !method.getTypeParameters().isEmpty() || !method.getThrownExceptions().isEmpty()
                || !sameDeclaredType(components.get(0).getType(), components.get(0).isVarArgs(), method.getType())) return Optional.empty();
        return Optional.of(method);
    }

    private static boolean sameDeclaredType(Type component, boolean varargs, Type accessor) {
        // A varargs record component's semantic type is an array. JavaParser's
        // implicit wrapper incorrectly exposes the element type; do not trust it.
        // Keep the original component for contextual resolution (clones have no parent).
        Type a = component.clone(), b = accessor.clone();
        if (varargs) a = new com.github.javaparser.ast.type.ArrayType(a);
        a.walk(n -> { if (n instanceof Type t) t.getAnnotations().clear(); });
        b.walk(n -> { if (n instanceof Type t) t.getAnnotations().clear(); });
        if (a.equals(b)) return true;
        // Permit imported-vs-qualified spelling, but never erase generic/array types.
        try { return (component.resolve().describe() + (varargs ? "[]" : "")).equals(accessor.resolve().describe()); }
        catch (RuntimeException | StackOverflowError unresolved) { return false; }
    }
}
