package io.traqen.javaindex;

import java.io.IOException;
import java.nio.file.*;
import java.nio.file.attribute.BasicFileAttributes;
import java.util.*;

/** Opt-in, metadata-only discovery of standard Maven/Gradle Java roots. Never runs a build. */
final class ProjectRoots {
    record Inputs(List<String> mainRoots, List<String> testRoots) { }
    private static final Set<String> SKIP = Set.of(".git", "target", "build", "classes", "node_modules",
            ".gradle", ".idea", ".toolchain", ".traqen");

    static Inputs discover(Path repository) throws IOException {
        Path root = repository.toRealPath();
        SortedSet<String> main = new TreeSet<>(), tests = new TreeSet<>();
        Files.walkFileTree(root, new SimpleFileVisitor<>() {
            @Override public FileVisitResult preVisitDirectory(Path dir, BasicFileAttributes attrs) throws IOException {
                String relative = root.relativize(dir).toString().replace('\\', '/');
                if (!dir.equals(root) && Files.exists(dir.resolve(".git"), LinkOption.NOFOLLOW_LINKS)) {
                    // A whole selected Java root cannot safely authorize an unrelated nested
                    // repository. Fail before parsing rather than let the directory solver read it.
                    if (relative.matches("(?:.*/)?src/(?:main|test)/java(?:/.*)?"))
                        throw new IOException("Nested Git repository in a Java source root is not supported");
                    return FileVisitResult.SKIP_SUBTREE;
                }
                if (!dir.equals(root) && SKIP.contains(dir.getFileName().toString()))
                    return FileVisitResult.SKIP_SUBTREE;
                if (relative.matches("(?:.*/)?src/main/java")) {
                    main.add(relative);
                    return FileVisitResult.CONTINUE;
                }
                if (relative.matches("(?:.*/)?src/test/java")) {
                    tests.add(relative);
                    return FileVisitResult.CONTINUE;
                }
                return FileVisitResult.CONTINUE;
            }
            // walkFileTree does not follow symbolic links. Selected roots are subsequently
            // validated by the analyzers, including every file below each selected root.
        });
        return new Inputs(List.copyOf(main), List.copyOf(tests));
    }
}
