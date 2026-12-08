package io.traqen.javaindex;

import java.io.IOException;
import java.nio.file.*;
import java.util.*;
import org.junit.jupiter.api.Test;
import static org.junit.jupiter.api.Assertions.*;

class ClasspathInputTest {
    private static Path workspace() throws IOException {
        Path parent = Path.of("target/tmp"); Files.createDirectories(parent);
        return Files.createTempDirectory(parent, "classpath-").toAbsolutePath();
    }
    @Test void readsOnlyDeduplicatedSortedWorkspaceDependencyJars() throws Exception {
        Path root = workspace(), a = root.resolve(".toolchain/m2/a/one.jar"), b = root.resolve(".toolchain/m2/b/two.jar");
        Files.createDirectories(a.getParent()); Files.createDirectories(b.getParent());
        Files.write(a, new byte[0]); Files.write(b, new byte[0]);
        Path input = root.resolve("cp.txt"); Files.writeString(input, String.join(java.io.File.pathSeparator, b.toString(), a.toString(), a.toString())+"\n");
        assertEquals(List.of(a,b), ClasspathInput.read(input, root));
        Files.writeString(input, "\n"); assertEquals(List.of(), ClasspathInput.read(input, root));
    }
    @Test void rejectsClassesOutsideCacheMissingAndNonJar() throws Exception {
        Path root = workspace(), input = root.resolve("cp.txt"), cache = root.resolve(".toolchain/m2");
        Files.createDirectories(cache.resolve("classes")); Files.writeString(cache.resolve("x.txt"), "");
        Path outside = root.resolve("outside.jar"); Files.writeString(outside, "");
        for (Path bad : List.of(cache.resolve("classes"),cache.resolve("missing.jar"),cache.resolve("x.txt"),outside)) {
            Files.writeString(input, bad.toString()); assertThrows(IOException.class, () -> ClasspathInput.read(input,root));
        }
    }
    @Test void rejectsSymlinkedInputAndJar() throws Exception {
        Path root = workspace(), cache = root.resolve(".toolchain/m2"); Files.createDirectories(cache);
        Path jar = cache.resolve("x.jar"), alias = cache.resolve("alias.jar"), input = root.resolve("cp.txt"), link = root.resolve("link.txt");
        Files.writeString(jar, ""); Files.createSymbolicLink(alias, jar);
        Files.writeString(input,alias.toString()); Files.createSymbolicLink(link,input);
        assertThrows(IOException.class, () -> ClasspathInput.read(input,root));
        assertThrows(IOException.class, () -> ClasspathInput.read(link,root));
    }
}
