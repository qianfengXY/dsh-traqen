package io.traqen.javaindex;

/** Deterministic precedence; absence of proof is never treated as a library call. */
final class UnresolvedCallClassification {
    private UnresolvedCallClassification() { }
    static String category(boolean generatedDeclaration, boolean frameworkDeclaration,
                           boolean callbackBusinessCallsCovered, boolean externalLibrary) {
        if (generatedDeclaration) return "generated";
        if (frameworkDeclaration) return "framework";
        if (callbackBusinessCallsCovered) return "wrapper";
        if (externalLibrary) return "library";
        return "unknown";
    }
}
