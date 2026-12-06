package io.traqen.javaindex;

import com.github.javaparser.ast.body.*;
import com.github.javaparser.ast.expr.MethodCallExpr;
import com.github.javaparser.resolution.declarations.ResolvedMethodDeclaration;
import java.nio.file.Path;
import java.util.*;

/** Framework boundary: the serialized fact vocabulary is deliberately language-neutral. */
interface DataOperationAdapter {
    record Source(String name, String file, TypeDeclaration<?> ast) { }
    /** An access already proven by the historical resolver; adapters must not infer new calls. */
    record Access(String caller, String owner, String entity, String table, String operation,
                  String file, MethodDeclaration method, MethodCallExpr call,
                  ResolvedMethodDeclaration declaration, List<String> candidates) { }
    record Context(Path root, List<String> roots, Map<String, Source> sources) { }
    record Operation(String id, Map<String, Object> node, Map<String, Object> fact) { }
    String name();
    Optional<Operation> operation(Context context, Access access, boolean declared);
    /** Facts for an emitted mapper declaration that had no proven historical access; no edges are inferred. */
    Optional<Map<String, Object>> declaration(Context context, Source source, MethodDeclaration method, String entity, String table);
    /** Annotations/XML on an already emitted method, never arbitrary unreachable methods. */
    Optional<Map<String, Object>> declaredSql(Context context, Source source, MethodDeclaration method);
}
