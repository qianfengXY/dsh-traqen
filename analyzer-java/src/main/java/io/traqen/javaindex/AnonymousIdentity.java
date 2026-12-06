package io.traqen.javaindex;

import com.github.javaparser.ast.Node;
import com.github.javaparser.ast.body.MethodDeclaration;
import com.github.javaparser.ast.expr.ObjectCreationExpr;
import com.github.javaparser.ast.type.ClassOrInterfaceType;
import com.github.javaparser.ast.type.Type;
import java.nio.charset.StandardCharsets;
import java.security.MessageDigest;
import java.security.NoSuchAlgorithmException;
import java.util.*;

/** Shared source-only identity: independent of line offsets and symbol-solver availability. */
final class AnonymousIdentity {
    private AnonymousIdentity() { }

    static String owner(String enclosingClass, MethodDeclaration method, int ordinal) {
        String signature = "java:" + enclosingClass + "#" + method.getNameAsString()
                + "(" + String.join(",", parameterTypes(method)) + ")";
        try {
            String digest = HexFormat.of().formatHex(MessageDigest.getInstance("SHA-256")
                    .digest(signature.getBytes(StandardCharsets.UTF_8))).substring(0, 16);
            return enclosingClass + "$anonymous$" + method.getNameAsString() + "$" + digest + "$" + ordinal;
        } catch (NoSuchAlgorithmException impossible) { throw new IllegalStateException(impossible); }
    }

    static ObjectCreationExpr enclosingAnonymous(Node node) {
        Node child = node;
        for (Node parent = node.getParentNode().orElse(null); parent != null; parent = parent.getParentNode().orElse(null)) {
            if (parent instanceof ObjectCreationExpr creation && creation.getAnonymousClassBody().isPresent()) {
                // Constructor arguments/scopes are evaluated in the containing lexical context,
                // not in the newly declared anonymous body.
                for (Node member : creation.getAnonymousClassBody().orElseThrow())
                    if (member == child) return creation;
            }
            child = parent;
        }
        return null;
    }

    /** Erased source spelling, including varargs-as-array, preserves overload identity. */
    static List<String> parameterTypes(MethodDeclaration method) {
        return method.getParameters().stream().map(parameter -> {
            Type copy = parameter.getType().clone();
            List<Node> nodes = new ArrayList<>();
            copy.walk(nodes::add);
            for (Node node : nodes) {
                if (node instanceof ClassOrInterfaceType reference) reference.removeTypeArguments();
                if (node instanceof Type type) type.getAnnotations().clear();
            }
            return copy.asString() + (parameter.isVarArgs() ? "[]" : "");
        }).toList();
    }
}
