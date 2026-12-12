package io.traqen.javaindex;

import com.github.javaparser.JavaParser;
import com.github.javaparser.ParserConfiguration;
import com.github.javaparser.ast.CompilationUnit;
import com.github.javaparser.ast.Node;
import com.github.javaparser.resolution.cache.Cache;
import com.github.javaparser.resolution.cache.CacheStats;
import com.github.javaparser.symbolsolver.cache.GuavaCache;
import com.github.javaparser.symbolsolver.resolution.typesolvers.JavaParserTypeSolver;
import com.google.common.cache.CacheBuilder;
import java.nio.file.Path;
import java.util.ArrayDeque;
import java.util.HashMap;
import java.util.Map;
import java.util.Objects;
import java.util.Optional;

/**
 * One production-analysis snapshot, not a filesystem watcher or a test-source authorization layer.
 * Register only successfully parsed production units. If an early solver probe already parsed the
 * identical source snapshot, retain that solver's original unit and return it to the caller. All
 * parsers must use equivalent configurations; the caller must validate its fresh parse result before
 * calling pin. Test sources still belong in MemoryTypeSolver.
 * Pinned units are strongly held without eviction; all other file lookups (including negative and
 * partial/error parse results) use a bounded cache. Unpinned parsing and IOException behavior remain
 * JavaParserTypeSolver's own: it can accept a partial parse result, unlike production registration.
 *
 * <p>There is no mtime invalidation. Discard this object AND its solver graph for a new snapshot.
 * Directory listings and solved/unsolved names are independently cached, so pinning after lookups
 * is not a supported invalidation mechanism. Normalization is lexical, not symlink resolution;
 * the caller remains responsible for its existing source-root and symlink authorization checks.
 */
final class SourceAstCache {
    private static final int EXTRA_FILES = 256;
    private static final int DIRECTORIES = 128;
    private static final int FOUND_TYPES = 256;

    private final ParsedFilesCache parsedFiles = new ParsedFilesCache();

    CompilationUnit pin(Path file, CompilationUnit unit) {
        return parsedFiles.pin(file, unit);
    }

    JavaParserTypeSolver solver(Path root, ParserConfiguration configuration) {
        // Never share name caches: identical qualified names in different roots need different ASTs.
        return new JavaParserTypeSolver(normalize(root), new JavaParser(configuration), parsedFiles,
                bounded(DIRECTORIES), bounded(FOUND_TYPES));
    }

    private static Path normalize(Path path) {
        return Objects.requireNonNull(path, "path").toAbsolutePath().normalize();
    }

    private static <K, V> Cache<K, V> bounded(int maximumSize) {
        return GuavaCache.create(CacheBuilder.newBuilder().maximumSize(maximumSize).recordStats().build());
    }

    private static final class ParsedFilesCache implements Cache<Path, Optional<CompilationUnit>> {
        private final Map<Path, Optional<CompilationUnit>> pinned = new HashMap<>();
        private final Cache<Path, Optional<CompilationUnit>> extra = bounded(EXTRA_FILES);

        synchronized CompilationUnit pin(Path file, CompilationUnit unit) {
            Path key = normalize(file);
            Objects.requireNonNull(unit, "unit");
            Optional<CompilationUnit> previous = pinned.get(key);
            if (previous != null && previous.isPresent() && previous.get() != unit)
                throw new IllegalStateException("A different AST is already cached for " + key);
            if (previous == null) {
                Optional<CompilationUnit> warm = extra.get(key).orElse(Optional.empty());
                if (warm.isPresent() && warm.get() != unit) {
                    if (!sameSnapshot(key, warm.get(), unit))
                        throw new IllegalStateException("An incompatible source snapshot is already cached for " + key);
                    // Directory/name/solver caches may already reference this exact instance.
                    unit = warm.get();
                }
            }
            extra.remove(key);
            pinned.put(key, Optional.of(unit));
            return unit;
        }

        private static boolean sameSnapshot(Path key, CompilationUnit cached, CompilationUnit fresh) {
            if (!cached.equals(fresh)
                    || cached.getStorage().isEmpty() || fresh.getStorage().isEmpty()
                    || !normalize(cached.getStorage().orElseThrow().getPath()).equals(key)
                    || !normalize(fresh.getStorage().orElseThrow().getPath()).equals(key)
                    || cached.getTokenRange().isEmpty() || fresh.getTokenRange().isEmpty()
                    || !cached.getTokenRange().orElseThrow().toString()
                            .equals(fresh.getTokenRange().orElseThrow().toString())) return false;
            // Structural equality omits locations. Do not borrow stale evidence ranges, even
            // if only whitespace moved, or a recovered AST happens to have the same structure.
            ArrayDeque<Node> oldNodes = new ArrayDeque<>(), newNodes = new ArrayDeque<>();
            oldNodes.add(cached); newNodes.add(fresh);
            while (!oldNodes.isEmpty()) {
                Node oldNode = oldNodes.removeFirst(), newNode = newNodes.removeFirst();
                if (!oldNode.getRange().equals(newNode.getRange())
                        || oldNode.getChildNodes().size() != newNode.getChildNodes().size()) return false;
                oldNodes.addAll(oldNode.getChildNodes());
                newNodes.addAll(newNode.getChildNodes());
            }
            return true;
        }

        @Override public synchronized void put(Path file, Optional<CompilationUnit> value) {
            Path key = normalize(file);
            Objects.requireNonNull(value, "value");
            // Honor Cache.put replacement semantics even for explicitly pinned entries. The solver
            // only puts after a miss; it cannot replace a pin during the supported pre-pin lifecycle.
            if (pinned.containsKey(key)) pinned.put(key, value);
            else extra.put(key, value);
        }

        @Override public synchronized Optional<Optional<CompilationUnit>> get(Path file) {
            Path key = normalize(file);
            Optional<CompilationUnit> value = pinned.get(key);
            return value == null ? extra.get(key) : Optional.of(value);
        }

        @Override public synchronized void remove(Path file) {
            Path key = normalize(file);
            pinned.remove(key);
            extra.remove(key);
        }

        @Override public synchronized void removeAll() {
            pinned.clear();
            extra.removeAll();
        }

        @Override public synchronized boolean contains(Path file) {
            return get(file).isPresent();
        }

        @Override public synchronized long size() {
            return pinned.size() + extra.size();
        }

        @Override public synchronized boolean isEmpty() {
            return size() == 0;
        }

        /** Statistics cover only the bounded delegate; pin hits are deliberately not counted. */
        @Override public synchronized CacheStats stats() {
            return extra.stats();
        }
    }
}
