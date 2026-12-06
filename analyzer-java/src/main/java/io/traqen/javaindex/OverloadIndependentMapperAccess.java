package io.traqen.javaindex;

import com.github.javaparser.ast.body.ClassOrInterfaceDeclaration;
import com.github.javaparser.ast.body.TypeDeclaration;
import com.github.javaparser.resolution.declarations.ResolvedMethodDeclaration;
import com.github.javaparser.resolution.declarations.ResolvedReferenceTypeDeclaration;
import com.github.javaparser.resolution.types.ResolvedReferenceType;
import com.github.javaparser.resolution.types.ResolvedType;
import java.util.ArrayList;
import java.util.Collection;
import java.util.HashMap;
import java.util.HashSet;
import java.util.List;
import java.util.Map;
import java.util.Optional;
import java.util.Set;
import java.util.TreeMap;
import java.util.TreeSet;

/**
 * Conservative evidence for a mapper operation when choosing an overload is unnecessary.
 *
 * <p>This helper does not resolve a method call, bind a mapper's entity, or emit graph facts. The
 * caller must first prove the receiver's entity/table using its normal mapper validation (in
 * particular, an unbound {@code BaseMapperX<T>} is not a valid mapper). An empty result means that
 * no overload-independent access may be inferred; the original unresolved-call diagnostic stays.
 *
 * <p>Each declaration in the complete, strictly resolved hierarchy is inspected. In particular,
 * {@code getAllMethods()} must not be used here: override suppression would hide a project method
 * behind/in front of a library declaration and destroy the all-candidates proof.
 */
public final class OverloadIndependentMapperAccess {
    private static final String BASE_MAPPER = "com.baomidou.mybatisplus.core.mapper.BaseMapper";
    private static final String MYBATIS_PLUS_PREFIX = "com.baomidou.mybatisplus.";
    private final Map<String, TypeDeclaration<?>> sourceTypes;
    private final Set<String> duplicateSourceNames;

    public OverloadIndependentMapperAccess(Map<String, ? extends TypeDeclaration<?>> sourceTypes,
                                          Set<String> duplicateSourceNames) {
        this.sourceTypes = new TreeMap<>();
        this.sourceTypes.putAll(sourceTypes);
        this.duplicateSourceNames = Set.copyOf(duplicateSourceNames);
    }

    /** Declaration signatures retain generics and varargs rather than using graph-ID erasure. */
    public record Result(String operation, List<String> candidateMethods) {
        public Result {
            candidateMethods = List.copyOf(candidateMethods);
        }
    }

    /**
     * Returns all same-name, arity-compatible declarations, sorted by their full signatures, only
     * when every one is an allowed mapper-library declaration with the same known operation.
     * Argument types are deliberately not used: this is not overload selection or dispatch.
     */
    public Optional<Result> resolve(ResolvedReferenceType receiver, String methodName, int argumentCount) {
        if (receiver == null || methodName == null || argumentCount < 0) return Optional.empty();
        try {
            String receiverName = receiver.getQualifiedName();
            TypeDeclaration<?> source = sourceTypes.get(receiverName);
            if (!(source instanceof ClassOrInterfaceDeclaration sourceInterface)
                    || !sourceInterface.isInterface()) return Optional.empty();
            Hierarchy hierarchy = new Hierarchy();
            hierarchy.visit(receiver);
            HierarchyNode baseMapper = hierarchy.nodes.get(BASE_MAPPER);
            if (baseMapper == null || !baseMapper.declaration().isInterface()) return Optional.empty();

            Set<String> signatures = new TreeSet<>();
            List<String> operations = new ArrayList<>();
            for (HierarchyNode node : hierarchy.nodes.values()) {
                for (ResolvedMethodDeclaration method : node.declaration().getDeclaredMethods()) {
                    if (!method.getName().equals(methodName) || !arityCompatible(method, argumentCount)) continue;
                    String owner = method.declaringType().getQualifiedName();
                    // A declaration returned for the wrong owner would invalidate completeness.
                    if (!owner.equals(node.declaration().getQualifiedName()) || owner.equals(receiverName)
                            || !allowedOwner(owner, node.declaration(), hierarchy)) return Optional.empty();
                    signatures.add(fullSignature(method));
                    operations.add(operation(method.getName()));
                }
            }
            return commonOperation(operations).map(value -> new Result(value, List.copyOf(signatures)));
        } catch (RuntimeException | StackOverflowError unresolvedOrIncomplete) {
            // Missing ancestors, lazy generic types, or declaration failures cannot prove "all".
            return Optional.empty();
        }
    }

    /**
     * Pure consistency check, separately testable with artificial mixed candidate operations.
     * With the current name-prefix classifier, real same-name candidates necessarily have the
     * same operation; a select/update mixture cannot arise from one method name.
     */
    static Optional<String> commonOperation(Collection<String> operations) {
        String common = null;
        for (String value : operations) {
            if (!"read".equals(value) && !"write".equals(value)) return Optional.empty();
            if (common != null && !common.equals(value)) return Optional.empty();
            common = value;
        }
        return Optional.ofNullable(common);
    }

    private static String operation(String name) {
        if (name.startsWith("select") || name.startsWith("exists") || name.startsWith("count")) return "read";
        if (name.startsWith("insert") || name.startsWith("update") || name.startsWith("delete")) return "write";
        return "unknown";
    }

    private boolean allowedOwner(String owner, ResolvedReferenceTypeDeclaration declaration, Hierarchy hierarchy) {
        if (!declaration.isInterface()) return false;
        if (owner.startsWith(MYBATIS_PLUS_PREFIX)) return true;
        TypeDeclaration<?> source = sourceTypes.get(owner);
        return source instanceof ClassOrInterfaceDeclaration sourceInterface && sourceInterface.isInterface()
                && sourceInterface.getNameAsString().equals("BaseMapperX")
                && declaration.getName().equals("BaseMapperX")
                && declaration.toAst().filter(TypeDeclaration.class::isInstance).isPresent()
                && hierarchy.reachesBaseMapper(owner, new HashSet<>());
    }

    private static boolean arityCompatible(ResolvedMethodDeclaration method, int argumentCount) {
        int count = method.getNumberOfParams();
        boolean variadic = count > 0 && method.getParam(count - 1).isVariadic();
        for (int i = 0; i < count - 1; i++) {
            if (method.getParam(i).isVariadic()) throw new IllegalStateException("Non-final varargs parameter");
        }
        return variadic ? argumentCount >= count - 1 : argumentCount == count;
    }

    private static String fullSignature(ResolvedMethodDeclaration method) {
        List<String> parameters = new ArrayList<>();
        for (int i = 0; i < method.getNumberOfParams(); i++) {
            ResolvedType type = method.getParam(i).getType();
            if (method.getParam(i).isVariadic()) {
                // Both source and binary declarations expose the varargs parameter as an array.
                if (!type.isArray()) throw new IllegalStateException("Varargs parameter is not an array");
                parameters.add(type.asArrayType().getComponentType().describe() + "...");
            } else {
                parameters.add(type.describe());
            }
        }
        return method.declaringType().getQualifiedName() + "#" + method.getName()
                + "(" + String.join(",", parameters) + ")";
    }

    private record HierarchyNode(ResolvedReferenceTypeDeclaration declaration, List<String> parents) { }

    private final class Hierarchy {
        private final Map<String, HierarchyNode> nodes = new TreeMap<>();
        private final Map<String, String> instantiations = new HashMap<>();
        private final Set<String> active = new HashSet<>();

        private void visit(ResolvedReferenceType type) {
            String name = type.getQualifiedName();
            String description = type.describe(); // Force lazy generic type resolution, too.
            if (duplicateSourceNames.contains(name)) throw new IllegalStateException("Duplicate source type: " + name);
            String previous = instantiations.putIfAbsent(name, description);
            if (previous != null && !previous.equals(description)) {
                throw new IllegalStateException("Conflicting ancestor instantiations: " + name);
            }
            if (active.contains(name)) throw new IllegalStateException("Cyclic ancestor: " + name);
            if (nodes.containsKey(name)) return;
            ResolvedReferenceTypeDeclaration declaration = type.getTypeDeclaration().orElseThrow();
            if (!declaration.getQualifiedName().equals(name)) throw new IllegalStateException("Inconsistent ancestor name");
            if (sourceTypes.containsKey(name)) {
                TypeDeclaration<?> resolvedSource = declaration.toAst().filter(TypeDeclaration.class::isInstance)
                        .map(node -> (TypeDeclaration<?>) node).orElseThrow();
                if (!resolvedSource.getFullyQualifiedName().orElseThrow().equals(name)) {
                    throw new IllegalStateException("Inconsistent source ancestor: " + name);
                }
            }
            active.add(name);
            List<ResolvedReferenceType> parents = new ArrayList<>();
            // false is essential: true silently drops unknown source ancestors.
            for (ResolvedReferenceType parent : declaration.getAncestors(false)) {
                ResolvedType substituted = type.typeParametersMap().replaceAll(parent);
                if (!substituted.isReferenceType()) throw new IllegalStateException("Non-reference ancestor");
                parents.add(substituted.asReferenceType());
            }
            parents.sort(java.util.Comparator.comparing(ResolvedReferenceType::describe));
            List<String> parentNames = new ArrayList<>();
            for (ResolvedReferenceType parent : parents) {
                visit(parent);
                parentNames.add(parent.getQualifiedName());
            }
            nodes.put(name, new HierarchyNode(declaration, List.copyOf(parentNames)));
            active.remove(name);
        }

        private boolean reachesBaseMapper(String name, Set<String> visited) {
            if (!visited.add(name)) return false;
            HierarchyNode node = nodes.get(name);
            if (node == null) return false;
            if (name.equals(BASE_MAPPER)) return node.declaration().isInterface();
            for (String parent : node.parents()) {
                if (reachesBaseMapper(parent, visited)) return true;
            }
            return false;
        }
    }
}
