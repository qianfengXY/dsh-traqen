package io.traqen.javaindex;

import java.io.File;
import java.io.IOException;
import java.nio.file.*;
import java.util.*;
import java.util.regex.Pattern;

/** Read a Maven-generated classpath as JAR paths only, never a classes directory. */
final class ClasspathInput {
    private ClasspathInput() { }
    static List<Path> read(Path file, Path workspace) throws IOException {
        Path root = workspace.toRealPath(), input = WorkspacePaths.absolute(file, "Classpath");
        rejectSymlinks(input);
        if (!input.startsWith(root) || !Files.isRegularFile(input, LinkOption.NOFOLLOW_LINKS))
            throw new IOException("Classpath file must be an ordinary workspace file");
        String text = Files.readString(input).strip();
        if (text.isEmpty()) return List.of();
        SortedSet<Path> jars = new TreeSet<>();
        for (String item : text.split("(?:" + Pattern.quote(File.pathSeparator) + "|\\r?\\n)")) {
            Path path = WorkspacePaths.absolute(Path.of(item), "Classpath");
            rejectSymlinks(path);
            if (!path.startsWith(root.resolve(".toolchain/m2")) || !path.toString().endsWith(".jar")
                    || !Files.isRegularFile(path, LinkOption.NOFOLLOW_LINKS))
                throw new IOException("Classpath entries must be dependency JARs under workspace .toolchain/m2: " + item);
            jars.add(path);
        }
        return List.copyOf(jars);
    }
    private static void rejectSymlinks(Path path) throws IOException {
        Path checked = path.getRoot();
        for (Path segment : path) {
            checked = checked.resolve(segment);
            if (Files.isSymbolicLink(checked)) throw new IOException("Classpath paths must not contain symbolic links");
        }
    }
}
