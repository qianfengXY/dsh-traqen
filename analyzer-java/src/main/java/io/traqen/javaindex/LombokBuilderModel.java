package io.traqen.javaindex;

import com.github.javaparser.ast.Node;
import com.github.javaparser.ast.body.*;
import com.github.javaparser.ast.expr.*;
import com.github.javaparser.ast.nodeTypes.NodeWithAnnotations;
import com.github.javaparser.ast.type.Type;
import com.github.javaparser.ast.type.TypeParameter;
import com.github.javaparser.resolution.declarations.ResolvedTypeParameterDeclaration;
import com.github.javaparser.resolution.model.typesystem.ReferenceTypeImpl;
import com.github.javaparser.resolution.types.*;
import com.github.javaparser.symbolsolver.javaparsermodel.JavaParserFactory;
import com.github.javaparser.symbolsolver.resolution.typesolvers.CombinedTypeSolver;
import java.util.*;
import java.util.function.Function;

/**
 * A proof-only model of default Lombok Builder calls. No generated declaration is inserted into
 * the AST or graph. Intermediate generated builders are opaque; only build() exposes its proven
 * result type. A real partial builder also exposes its real type to the ordinary method solver.
 * Semantics: projectlombok.org/features/Builder and Lombok v1.18.38 HandleBuilder.java.
 */
final class LombokBuilderModel {
    record Problem(Node node, String reason) { }
    private record Slot(String name, Type type, boolean defaulted) { }
    private record Spec(TypeDeclaration<?> owner, Node target, String builderName,
                        boolean toBuilder, List<Slot> slots, List<TypeParameter> parameters,
                        ClassOrInterfaceDeclaration handwritten) { }
    private record State(Spec spec, List<ResolvedType> arguments) { }
    record Call(Optional<ResolvedType> type, State state) { }

    private final CombinedTypeSolver solver;
    private final Map<String, Spec> owners = new HashMap<>();
    private final Map<String, Spec> builders = new HashMap<>();
    private final Map<MethodCallExpr, Optional<Call>> calls = new IdentityHashMap<>();
    private final Set<MethodCallExpr> inProgress = Collections.newSetFromMap(new IdentityHashMap<>());
    private static final int MAX_DEPTH = 128;

    LombokBuilderModel(CombinedTypeSolver solver) { this.solver = Objects.requireNonNull(solver); }

    List<Problem> register(TypeDeclaration<?> owner, LombokConfiguration.Settings settings, boolean duplicate) {
        List<Node> targets = new ArrayList<>();
        if (has(owner, "lombok.Builder")) targets.add(owner);
        for (BodyDeclaration<?> member : owner.getMembers())
            if ((member instanceof ConstructorDeclaration || member instanceof MethodDeclaration)
                    && has(member, "lombok.Builder")) targets.add(member);
        if (has(owner, "lombok.experimental.SuperBuilder"))
            return List.of(new Problem(owner, "@SuperBuilder is unsupported."));
        if (targets.isEmpty()) return List.of();
        if (!(owner instanceof ClassOrInterfaceDeclaration declaration) || declaration.isInterface())
            return List.of(new Problem(owner, "Only concrete class Builder owners are supported."));
        Node target = targets.get(0);
        String reason = null;
        if (duplicate) reason = "The source type is not unique.";
        else if (targets.size() != 1) reason = "Multiple Builder targets on one owner are unsupported.";
        else if (owner.findAncestor(TypeDeclaration.class).isPresent() && !owner.isStatic()
                && !(owner.getParentNode().orElse(null) instanceof ClassOrInterfaceDeclaration p && p.isInterface()))
            reason = "A Builder owner must not be a non-static nested class.";
        else if (settings == null || !settings.valid("lombok.builder.*"))
            reason = "Builder configuration or its configuration boundary is unsupported.";
        else if (target == owner && (!settings.valid("lombok.accessors.prefix") || !settings.prefixes().isEmpty()))
            reason = "Configured Builder field prefixes are unsupported.";
        else if (target instanceof MethodDeclaration method && !method.isStatic())
            reason = "Only static method Builder targets are supported.";
        else if (target instanceof ConstructorDeclaration constructor && !constructor.getTypeParameters().isEmpty())
            reason = "Builder constructors must not declare type parameters.";
        else if (!(target instanceof MethodDeclaration) && ((ClassOrInterfaceDeclaration) owner).isAbstract())
            reason = "An abstract class cannot be built by a constructor Builder.";
        AnnotationExpr annotation = ((NodeWithAnnotations<?>) target).getAnnotations().stream()
                .filter(a -> matches(a, "lombok.Builder")).findFirst().orElseThrow();
        boolean toBuilder = false;
        if (annotation instanceof NormalAnnotationExpr normal) {
            Set<String> names = new HashSet<>();
            for (MemberValuePair pair : normal.getPairs()) {
                if (!names.add(pair.getNameAsString()) || !pair.getNameAsString().equals("toBuilder")
                        || !(pair.getValue() instanceof BooleanLiteralExpr)) reason = "Custom or nonliteral Builder attributes are unsupported.";
                else toBuilder = pair.getValue().asBooleanLiteralExpr().getValue();
            }
        } else if (!(annotation instanceof MarkerAnnotationExpr)) reason = "Custom Builder attributes are unsupported.";
        List<Slot> slots = new ArrayList<>();
        List<TypeParameter> parameters = new ArrayList<>();
        String builderName = owner.getNameAsString() + "Builder";
        if (target == owner) {
            parameters.addAll(((ClassOrInterfaceDeclaration) owner).getTypeParameters());
            boolean value = has(owner, "lombok.Value") || has(owner, "lombok.experimental.Value");
            for (FieldDeclaration field : owner.getFields()) {
                if (field.isStatic()) continue;
                if (unsupportedMember(field)) reason = "@Singular, @Builder.ObtainVia or field-default customization is unsupported.";
                if (hasPrefix(field) || hasPrefix(owner)) reason = "Annotated Builder field prefixes are unsupported.";
                for (VariableDeclarator variable : field.getVariables()) {
                    if (variable.getNameAsString().startsWith("$")) continue;
                    boolean defaulted = has(field, "lombok.Builder.Default");
                    boolean isFinal = field.isFinal() || value && !has(field, "lombok.experimental.NonFinal");
                    if (isFinal && variable.getInitializer().isPresent() && !defaulted) continue;
                    slots.add(new Slot(variable.getNameAsString(), variable.getType(), defaulted && variable.getInitializer().isPresent()));
                }
            }
        } else {
            CallableDeclaration<?> callable = (CallableDeclaration<?>) target;
            if (target instanceof MethodDeclaration method) {
                parameters.addAll(method.getTypeParameters());
                Type returned = method.getType();
                if (returned.isClassOrInterfaceType()) {
                    builderName = returned.asClassOrInterfaceType().getNameAsString() + "Builder";
                    if (parameters.stream().anyMatch(p -> p.getNameAsString().equals(returned.asString())))
                        reason = "A type-variable method return requires a custom Builder class name.";
                } else if (returned.isPrimitiveType() || returned.isVoidType()) {
                    String name = returned.asString();
                    builderName = Character.toUpperCase(name.charAt(0)) + name.substring(1) + "Builder";
                } else reason = "Array and other non-named method Builder results are unsupported.";
            } else parameters.addAll(((ClassOrInterfaceDeclaration) owner).getTypeParameters());
            for (Parameter parameter : callable.getParameters()) {
                if (unsupportedMember(parameter)) reason = "@Singular or @Builder.ObtainVia is unsupported.";
                if (parameter.isVarArgs()) reason = "Varargs Builder targets are unsupported.";
                slots.add(new Slot(parameter.getNameAsString(), parameter.getType(), false));
            }
        }
        if (target == owner && !constructorAvailable(owner, slots)) reason = "No compatible Builder target constructor can be proven.";
        if (target == owner && hasPrefix(owner)) reason = "Annotated Builder field prefixes are unsupported.";
        if (has(owner, "lombok.experimental.FieldDefaults")) reason = "@FieldDefaults on a Builder owner is unsupported.";
        ClassOrInterfaceDeclaration handwritten = null;
        for (BodyDeclaration<?> member : owner.getMembers()) if (member instanceof TypeDeclaration<?> nested && nested.getNameAsString().equals(builderName)) {
            if (!(nested instanceof ClassOrInterfaceDeclaration c) || c.isInterface() || !c.isStatic()
                    || c.isAbstract() || !c.getExtendedTypes().isEmpty() || !c.getImplementedTypes().isEmpty()
                    || c.getTypeParameters().size() != parameters.size()
                    || !c.getConstructors().isEmpty() && c.getConstructors().stream().noneMatch(k -> k.getParameters().isEmpty()))
                reason = "The handwritten Builder structure cannot be proven compatible.";
            else handwritten = c;
        }
        if (handwritten != null) {
            if (!parameters.isEmpty()) reason = "Generic handwritten Builder structures are unsupported.";
            for (String generator : List.of("lombok.Data", "lombok.Value", "lombok.Getter", "lombok.Setter", "lombok.Builder",
                    "lombok.NoArgsConstructor", "lombok.AllArgsConstructor", "lombok.RequiredArgsConstructor", "lombok.experimental.SuperBuilder"))
                if (has(handwritten, generator)) reason = "Method-generating annotations on a handwritten Builder are unsupported.";
            for (Slot slot : slots) for (FieldDeclaration field : handwritten.getFields()) for (VariableDeclarator variable : field.getVariables()) {
                boolean valueField = variable.getNameAsString().equals(slot.name() + (slot.defaulted() ? "$value" : ""));
                boolean flagField = slot.defaulted() && variable.getNameAsString().equals(slot.name() + "$set");
                if (!valueField && !flagField) continue;
                try {
                    String expected = flagField ? "boolean" : slot.type().resolve().describe();
                    if (field.isStatic() || field.isFinal() || !variable.getType().resolve().describe().equals(expected))
                        reason = "A handwritten Builder field conflicts with a generated field.";
                } catch (RuntimeException | StackOverflowError uncertain) {
                    reason = "A handwritten Builder field type cannot be proven compatible.";
                }
            }
        }
        if (reason != null) return List.of(new Problem(target, reason));
        Spec spec = new Spec(owner, target, builderName, toBuilder, List.copyOf(slots), List.copyOf(parameters), handwritten);
        if (toBuilder && target instanceof MethodDeclaration) {
            try { toBuilderArguments(spec, new ReferenceTypeImpl(owner.resolve())); }
            catch (RuntimeException | StackOverflowError uncertain) {
                return List.of(new Problem(target, "Static method toBuilder requires a proven own-type return and complete type-parameter mapping."));
            }
        }
        if (toBuilder && target != owner && !toBuilderFieldsCompatible(spec))
            return List.of(new Problem(target, "toBuilder parameter values cannot be proven readable from compatible own instance fields."));
        owners.put(name(owner), spec);
        if (handwritten != null) builders.put(name(handwritten), spec);
        return List.of();
    }

    Optional<Call> call(MethodCallExpr call, TypeDeclaration<?> lexicalOwner, Function<Expression, Optional<ResolvedType>> types) {
        return call(call, lexicalOwner, types, 0);
    }

    record Proof(String owner, Node declaration, List<Node> fields) { }

    /** Reuses the exact validated Builder state machine; opaque builders never become graph nodes. */
    Optional<Proof> proof(MethodCallExpr call, TypeDeclaration<?> lexicalOwner, Function<Expression, Optional<ResolvedType>> types) {
        Optional<Call> modeled = call(call, lexicalOwner, types);
        if (modeled.isEmpty()) return Optional.empty();
        State state = modeled.get().state();
        if (state == null && call.getScope().isPresent()) state = state(call.getScope().get(), lexicalOwner, types, 0).orElse(null);
        if (state == null) return Optional.empty();
        Spec spec = state.spec();
        List<Node> fields = spec.slots().stream().filter(s -> s.name().equals(call.getNameAsString())
                || Set.of("builder", "toBuilder", "build").contains(call.getNameAsString())).map(s -> (Node)s.type().getParentNode().orElse(s.type())).toList();
        return Optional.of(new Proof(name(spec.owner()), spec.target(), fields));
    }

    private Optional<Call> call(MethodCallExpr call, TypeDeclaration<?> lexicalOwner,
                                Function<Expression, Optional<ResolvedType>> types, int depth) {
        Optional<Call> cached = calls.get(call);
        if (cached != null) return cached;
        if (depth > MAX_DEPTH || !inProgress.add(call)) return Optional.empty();
        Optional<Call> result;
        try { result = compute(call, lexicalOwner, types, depth); }
        catch (RuntimeException | StackOverflowError uncertain) { result = Optional.empty(); }
        finally { inProgress.remove(call); }
        calls.put(call, result);
        return result;
    }

    private Optional<Call> compute(MethodCallExpr call, TypeDeclaration<?> lexicalOwner,
                                    Function<Expression, Optional<ResolvedType>> types, int depth) {
        if (call.getArguments().isEmpty() && (call.getNameAsString().equals("builder") || call.getNameAsString().equals("toBuilder"))) {
            boolean to = call.getNameAsString().equals("toBuilder");
            Spec spec;
            Optional<ResolvedType> receiver = Optional.empty();
            boolean classAccess = false;
            if (call.getScope().isEmpty()) {
                spec = owners.get(name(lexicalOwner));
                if (to && !instanceContext(call, lexicalOwner)) return Optional.empty();
                if (to) receiver = Optional.of(new ReferenceTypeImpl(lexicalOwner.resolve()));
            } else {
                Expression scope = unwrap(call.getScope().orElseThrow());
                String text = scope.toString();
                String root = text.split("\\.", 2)[0];
                String ownerName = null;
                if (text.matches("[\\p{javaJavaIdentifierStart}][\\p{javaJavaIdentifierPart}]*(?:\\.[\\p{javaJavaIdentifierStart}][\\p{javaJavaIdentifierPart}]*)*") && !hasValueBinding(scope, root)) {
                    var solved = JavaParserFactory.getContext(scope, solver).solveType(text);
                    if (solved.isSolved()) { ownerName = solved.getCorrespondingDeclaration().getQualifiedName(); classAccess = true; }
                }
                if (!classAccess) {
                    if (scope instanceof NameExpr value && hasValueBinding(scope, value.getNameAsString())) {
                        // Resolve the value declaration itself: JavaParser can otherwise fall back to a
                        // namesake type when a local/parameter has an unknown declared type.
                        var context = JavaParserFactory.getContext(scope, solver);
                        if (context.localVariableDeclarationInScope(value.getNameAsString()).isPresent())
                            receiver = Optional.of(context.localVariableDeclarationInScope(value.getNameAsString()).orElseThrow().getType().resolve());
                        else if (context.parameterDeclarationInScope(value.getNameAsString()).isPresent())
                            receiver = Optional.of(context.parameterDeclarationInScope(value.getNameAsString()).orElseThrow().getType().resolve());
                        else receiver = Optional.of(context.solveSymbol(value.getNameAsString()).getCorrespondingDeclaration().getType());
                    } else receiver = types.apply(scope);
                    if (receiver.isEmpty() || !receiver.get().isReferenceType()) return Optional.empty();
                    ownerName = receiver.get().asReferenceType().getQualifiedName();
                }
                spec = owners.get(ownerName);
            }
            if (spec == null || !call.getArguments().isEmpty() || to && (classAccess || !spec.toBuilder())
                    || methods(spec.owner(), call.getNameAsString(), to ? 0 : -1)
                    || !accessible(spec.handwritten(), lexicalOwner)) return Optional.empty();
            List<ResolvedType> arguments;
            if (to) {
                if (call.getTypeArguments().isPresent()) return Optional.empty();
                arguments = toBuilderArguments(spec, receiver.orElseThrow());
            } else {
                // No target-type or chained-call inference is invented. Generic factories require explicit arguments.
                if (call.getTypeArguments().map(List::size).orElse(0) != spec.parameters().size()) return Optional.empty();
                arguments = call.getTypeArguments().isEmpty() ? List.of()
                        : call.getTypeArguments().orElseThrow().stream().map(Type::resolve).toList();
            }
            State state = new State(spec, arguments);
            if (!valid(state)) return Optional.empty();
            return Optional.of(new Call(realBuilderType(state), state));
        }
        if (call.getScope().isEmpty() || call.getTypeArguments().isPresent()) return Optional.empty();
        Optional<State> state = state(call.getScope().orElseThrow(), lexicalOwner, types, depth + 1);
        if (state.isEmpty()) return Optional.empty();
        Spec spec = state.get().spec();
        if (!accessible(spec.handwritten(), lexicalOwner) || methods(spec.handwritten(), call.getNameAsString(), -1)) return Optional.empty();
        if (call.getNameAsString().equals("build") && call.getArguments().isEmpty())
            return Optional.of(new Call(Optional.of(resultType(state.get())), null));
        if (call.getArguments().size() != 1) return Optional.empty();
        for (Slot slot : spec.slots()) if (slot.name().equals(call.getNameAsString())) {
            ResolvedType expected = substitute(slot.type().resolve(), state.get());
            Optional<ResolvedType> argument = types.apply(call.getArgument(0));
            if (argument.isEmpty() || !expected.isAssignableBy(argument.get())) return Optional.empty();
            return Optional.of(new Call(realBuilderType(state.get()), state.get()));
        }
        return Optional.empty();
    }

    private Optional<State> state(Expression expression, TypeDeclaration<?> lexicalOwner,
                                  Function<Expression, Optional<ResolvedType>> types, int depth) {
        expression = unwrap(expression);
        if (expression instanceof MethodCallExpr nested) {
            Optional<Call> modeled = call(nested, lexicalOwner, types, depth + 1);
            if (modeled.isPresent()) return Optional.ofNullable(modeled.get().state());
        }
        Optional<ResolvedType> type = types.apply(expression);
        if (type.isEmpty() || !type.get().isReferenceType()) return Optional.empty();
        ResolvedReferenceType reference = type.get().asReferenceType();
        Spec spec = builders.get(reference.getQualifiedName());
        if (spec == null) return Optional.empty();
        State state = new State(spec, reference.typeParametersValues());
        return valid(state) ? Optional.of(state) : Optional.empty();
    }

    private List<ResolvedType> toBuilderArguments(Spec spec, ResolvedType receiver) {
        if (!receiver.isReferenceType() || !receiver.asReferenceType().getQualifiedName().equals(name(spec.owner())))
            throw new IllegalArgumentException("toBuilder receiver is not the declared owner");
        List<ResolvedType> ownerArguments = receiver.asReferenceType().typeParametersValues();
        if (!(spec.target() instanceof MethodDeclaration method)) return ownerArguments;
        ResolvedType returned = method.getType().resolve();
        if (!returned.isReferenceType() || !returned.asReferenceType().getQualifiedName().equals(name(spec.owner())))
            throw new IllegalArgumentException("toBuilder must return its own type");
        List<ResolvedType> result = new ArrayList<>();
        for (TypeParameter parameter : spec.parameters()) {
            List<ResolvedType> positions = returned.asReferenceType().typeParametersValues();
            int position = -1;
            for (int i = 0; i < positions.size(); i++) if (positions.get(i).isTypeVariable()
                    && positions.get(i).asTypeVariable().asTypeParameter().getName().equals(parameter.getNameAsString())) position = i;
            if (position < 0 || position >= ownerArguments.size()) throw new IllegalArgumentException("Unmapped toBuilder type parameter");
            result.add(ownerArguments.get(position));
        }
        return result;
    }

    private boolean toBuilderFieldsCompatible(Spec spec) {
        try {
            State symbolic = new State(spec, toBuilderArguments(spec, new ReferenceTypeImpl(spec.owner().resolve())));
            for (Slot slot : spec.slots()) {
                List<VariableDeclarator> fields = new ArrayList<>();
                for (FieldDeclaration field : spec.owner().getFields()) if (!field.isStatic())
                    for (VariableDeclarator variable : field.getVariables()) if (variable.getNameAsString().equals(slot.name())) fields.add(variable);
                if (fields.size() != 1) return false;
                ResolvedType expected = substitute(slot.type().resolve(), symbolic);
                ResolvedType actual = fields.get(0).getType().resolve();
                // Symbolic owner arguments must stay identical; upper bounds do not prove an
                // arbitrary T can accept a concrete value (or a different type parameter).
                if (!concrete(expected) || !concrete(actual)) {
                    if (!expected.describe().equals(actual.describe())) return false;
                } else if (!expected.isAssignableBy(actual)) return false;
            }
            return true;
        } catch (RuntimeException | StackOverflowError uncertain) { return false; }
    }

    private boolean valid(State state) {
        Spec spec = state.spec();
        if (spec.toBuilder() && spec.target() instanceof MethodDeclaration)
            toBuilderArguments(spec, new ReferenceTypeImpl(spec.owner().resolve()));
        if (state.arguments().size() != spec.parameters().size()
                || state.arguments().stream().anyMatch(t -> t.isPrimitive() || t.isVoid() || !concrete(t))) return false;
        for (int i = 0; i < spec.parameters().size(); i++) for (var bound : spec.parameters().get(i).getTypeBound())
            if (!substitute(bound.resolve(), state).isAssignableBy(state.arguments().get(i))) return false;
        // Resolve every generated signature before accepting any part of the chain.
        for (Slot slot : spec.slots()) {
            ResolvedType expected = substitute(slot.type().resolve(), state);
            if (!concrete(expected)) return false;
            if (spec.handwritten() != null) for (FieldDeclaration field : spec.handwritten().getFields())
                for (VariableDeclarator variable : field.getVariables()) if (variable.getNameAsString().equals(slot.name() + (slot.defaulted() ? "$value" : ""))) {
                    ResolvedType actual = variable.getType().resolve();
                    var params = spec.handwritten().resolve().getTypeParameters();
                    for (int i = 0; i < params.size(); i++) actual = actual.replaceTypeVariables(params.get(i), state.arguments().get(i));
                    if (field.isStatic() || field.isFinal() || !actual.describe().equals(expected.describe())) return false;
                }
        }
        return concrete(resultType(state));
    }

    private ResolvedType resultType(State state) {
        if (state.spec().target() instanceof MethodDeclaration method) return substitute(method.getType().resolve(), state);
        return new ReferenceTypeImpl(state.spec().owner().resolve(), state.arguments());
    }

    private ResolvedType substitute(ResolvedType type, State state) {
        List<ResolvedTypeParameterDeclaration> parameters = state.spec().target() instanceof MethodDeclaration method
                ? method.resolve().getTypeParameters() : state.spec().owner().resolve().getTypeParameters();
        for (int i = 0; i < parameters.size(); i++) type = type.replaceTypeVariables(parameters.get(i), state.arguments().get(i));
        return type;
    }

    private Optional<ResolvedType> realBuilderType(State state) {
        return state.spec().handwritten() == null ? Optional.empty()
                : Optional.of(new ReferenceTypeImpl(state.spec().handwritten().resolve(), state.arguments()));
    }

    private static boolean constructorAvailable(TypeDeclaration<?> owner, List<Slot> slots) {
        if (!(owner instanceof ClassOrInterfaceDeclaration declaration)) return false;
        if (has(owner, "lombok.AllArgsConstructor")) {
            // The all-args handler supplies the constructor even alongside @NoArgsConstructor.
            // AccessLevel.NONE explicitly disables it; other access levels are legal in this nest.
            for (AnnotationExpr annotation : owner.getAnnotations()) if (matches(annotation, "lombok.AllArgsConstructor")
                    && annotation instanceof NormalAnnotationExpr normal)
                for (MemberValuePair pair : normal.getPairs()) if (pair.getNameAsString().equals("access")
                        && pair.getValue().toString().endsWith(".NONE")) return false;
            return true;
        }
        for (ConstructorDeclaration constructor : declaration.getConstructors()) {
            if (!constructor.getTypeParameters().isEmpty() || constructor.getParameters().size() != slots.size()) continue;
            boolean match = true;
            for (int i = 0; i < slots.size(); i++) {
                try {
                    if (constructor.getParameter(i).isVarArgs() || !constructor.getParameter(i).getType().resolve().describe()
                            .equals(slots.get(i).type().resolve().describe())) match = false;
                } catch (RuntimeException | StackOverflowError uncertain) { match = false; }
            }
            if (match) return true;
        }
        if (!declaration.getConstructors().isEmpty()) return false;
        if (has(owner, "lombok.NoArgsConstructor")) return slots.isEmpty();
        if (has(owner, "lombok.RequiredArgsConstructor")) return false;
        return true; // HandleBuilder generates its own all-args constructor.
    }

    private static boolean concrete(ResolvedType type) {
        if (type.isTypeVariable() || type.isWildcard()) return false;
        if (type.isArray()) return concrete(type.asArrayType().getComponentType());
        return !type.isReferenceType() || !type.asReferenceType().isRawType()
                && type.asReferenceType().typeParametersValues().stream().allMatch(LombokBuilderModel::concrete);
    }
    private static boolean methods(TypeDeclaration<?> owner, String name, int arity) {
        return owner != null && owner.getMethodsByName(name).stream().anyMatch(m -> arity < 0 || m.getParameters().size() == arity);
    }
    private static String name(TypeDeclaration<?> type) { return type.getFullyQualifiedName().orElseThrow(); }
    private static Expression unwrap(Expression expression) {
        while (expression instanceof EnclosedExpr enclosed) expression = enclosed.getInner();
        return expression;
    }
    private static boolean has(NodeWithAnnotations<?> node, String annotation) {
        return node.getAnnotations().stream().anyMatch(a -> matches(a, annotation));
    }
    private static boolean unsupportedMember(NodeWithAnnotations<?> node) {
        return has(node, "lombok.Singular") || has(node, "lombok.Builder.ObtainVia") || has(node, "lombok.experimental.FieldDefaults");
    }
    private static boolean hasPrefix(NodeWithAnnotations<?> node) {
        for (Node at = (Node) node; at != null; at = at.getParentNode().orElse(null)) {
            if (!(at instanceof NodeWithAnnotations<?> annotated)) continue;
            for (AnnotationExpr annotation : annotated.getAnnotations()) if (matches(annotation, "lombok.experimental.Accessors")) {
                if (!(annotation instanceof MarkerAnnotationExpr) && !(annotation instanceof NormalAnnotationExpr)) return true;
                if (annotation instanceof NormalAnnotationExpr normal) for (MemberValuePair pair : normal.getPairs())
                    if (pair.getNameAsString().equals("prefix")) return true;
            }
        }
        return false;
    }
    private boolean hasValueBinding(Expression expression, String name) {
        var context = JavaParserFactory.getContext(expression, solver);
        return context.localVariableDeclarationInScope(name).isPresent() || context.parameterDeclarationInScope(name).isPresent()
                || context.typePatternExprInScope(name).isPresent() || context.solveSymbol(name).isSolved();
    }
    private static boolean accessible(TypeDeclaration<?> type, TypeDeclaration<?> lexical) {
        if (type == null || type.isPublic()) return true;
        if (type.isPrivate() || type.isProtected()) {
            Node root = type;
            while (root.findAncestor(TypeDeclaration.class).isPresent()) root = root.findAncestor(TypeDeclaration.class).orElseThrow();
            return lexical == root || lexical.findAncestor(TypeDeclaration.class).orElse(null) == root;
        }
        return type.findCompilationUnit().flatMap(c -> c.getPackageDeclaration()).map(p -> p.getNameAsString()).orElse("")
                .equals(lexical.findCompilationUnit().flatMap(c -> c.getPackageDeclaration()).map(p -> p.getNameAsString()).orElse(""));
    }
    private static boolean instanceContext(Node node, TypeDeclaration<?> owner) {
        for (Node at = node; at != owner; at = at.getParentNode().orElse(null)) {
            if (at == null || at instanceof MethodDeclaration m && m.isStatic() || at instanceof InitializerDeclaration i && i.isStatic()) return false;
        }
        return true;
    }

    /** Strict annotation identity, including nested Builder.Default / Builder.ObtainVia spelling. */
    private static boolean matches(AnnotationExpr annotation, String expected) {
        try { return annotation.resolve().getQualifiedName().equals(expected); }
        catch (RuntimeException | StackOverflowError absent) {
            var unit = annotation.findCompilationUnit();
            if (unit.isEmpty()) return false;
            String written = annotation.getNameAsString();
            String root = written.split("\\.", 2)[0];
            if (unit.get().findAll(TypeDeclaration.class).stream().anyMatch(t -> t.getNameAsString().equals(root))) return false;
            if (written.equals(expected)) return unit.get().getImports().stream().noneMatch(i -> !i.isAsterisk() && i.getName().getIdentifier().equals(root));
            return unit.get().getImports().stream().filter(i -> !i.isAsterisk() && !i.isStatic()
                    && i.getName().getIdentifier().equals(root)).count() == 1
                    && unit.get().getImports().stream().anyMatch(i -> !i.isAsterisk() && !i.isStatic()
                    && (i.getNameAsString() + written.substring(root.length())).equals(expected));
        }
    }
}
