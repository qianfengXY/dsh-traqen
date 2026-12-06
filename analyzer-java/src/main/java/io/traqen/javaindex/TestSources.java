package io.traqen.javaindex;

import java.io.IOException;
import java.nio.file.*;
import java.nio.file.attribute.BasicFileAttributes;
import java.util.*;

/** Explicit authorization for test input. Never widen a package root to src/test/java. */
final class TestSources {
    record Inputs(List<String> roots, List<Path> files) { }

    static Inputs read(Path repo, List<String> supplied) throws IOException {
        SortedSet<String> roots = new TreeSet<>();
        SortedSet<Path> files = new TreeSet<>();
        for (String value : supplied) {
            Path relative = Path.of(value);
            if (value.isBlank() || value.contains("\\") || value.contains(":") || relative.isAbsolute()
                    || has(relative, "..") || forbidden(relative)
                    || !value.matches("(?:.*/)?src/test/java(?:/.*)?"))
                throw new IOException("test-root must be within repository src/test/java");
            Path directory = repo.resolve(relative.normalize()).normalize();
            if (!directory.startsWith(repo)) throw new IOException("test-root escapes repository");
            Path at = repo;
            for (Path part : repo.relativize(directory)) {
                at = at.resolve(part);
                if (Files.isSymbolicLink(at)) throw new IOException("Symbolic links in test roots are not supported");
            }
            if (!Files.isDirectory(directory, LinkOption.NOFOLLOW_LINKS))
                throw new IOException("test-root is not a directory: " + value);
            roots.add(repo.relativize(directory).toString().replace('\\', '/'));
            Files.walkFileTree(directory, new SimpleFileVisitor<>() {
                @Override public FileVisitResult preVisitDirectory(Path path, BasicFileAttributes attrs) throws IOException {
                    if (forbidden(repo.relativize(path))) throw new IOException("Forbidden test directory");
                    return FileVisitResult.CONTINUE;
                }
                @Override public FileVisitResult visitFile(Path path, BasicFileAttributes attrs) throws IOException {
                    if (attrs.isSymbolicLink()) throw new IOException("Symbolic links in test roots are not supported");
                    if (attrs.isRegularFile() && path.getFileName().toString().endsWith(".java")) files.add(path);
                    return FileVisitResult.CONTINUE;
                }
            });
        }
        return new Inputs(List.copyOf(roots), List.copyOf(files));
    }

    private static boolean has(Path path, String segment) {
        for (Path part : path) if (part.toString().equals(segment)) return true;
        return false;
    }
    private static boolean forbidden(Path path) {
        return has(path, "target") || has(path, ".git") || has(path, "classes");
    }
    private TestSources() { }
}
