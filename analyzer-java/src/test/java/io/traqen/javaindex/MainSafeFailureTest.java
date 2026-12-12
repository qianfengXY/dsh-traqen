package io.traqen.javaindex;

import org.junit.jupiter.api.Test;
import java.io.ByteArrayOutputStream;
import java.io.IOException;
import java.io.PrintStream;
import java.nio.charset.StandardCharsets;
import java.util.Arrays;
import static org.junit.jupiter.api.Assertions.*;

/** Synthetic exceptions only; no process launch or analyzer invocation. */
final class MainSafeFailureTest {
    private static StackTraceElement frame(String owner, String method) {
        return new StackTraceElement(owner, method, "SECRET_CONFIG.java", 123456);
    }

    private static String render(Exception failure, StackTraceElement... frames) {
        failure.setStackTrace(frames);
        ByteArrayOutputStream bytes = new ByteArrayOutputStream();
        Main.printSafeFailure(failure, new PrintStream(bytes, true, StandardCharsets.UTF_8));
        return bytes.toString(StandardCharsets.UTF_8).replace("\r\n", "\n");
    }

    @Test void caughtTypesOmitMessagesCausesAndLocations() {
        for (Exception failure : new Exception[] {
                new IOException("秘密 SECRET_CONFIG", new RuntimeException("cause-secret")),
                new IllegalArgumentException("SECRET_CONFIG\njava.lang.OutOfMemoryError")}) {
            String expected = failure instanceof IOException ? "java.io.IOException" : "java.lang.IllegalArgumentException";
            assertEquals(expected + "\n\tat io.traqen.javaindex.IndexDocument.write(Unknown Source)\n",
                    render(failure, frame("attacker.SECRET_CONFIG", "run"),
                            frame("io.traqen.javaindex.IndexDocument", "write"),
                            frame("io.traqen.javaindex.Main", "main")));
        }
    }

    @Test void ioSubclassesUseFixedCaughtCategoryNotDynamicClassName() {
        assertEquals("java.io.IOException\n", render(new java.nio.file.NoSuchFileException("SECRET_CONFIG")));
    }

    @Test void scanningStopsAtSixteenAndNeverIncludesUnknownSymbols() {
        StackTraceElement[] frames = new StackTraceElement[17];
        Arrays.fill(frames, frame("io.traqen.javaindex.SECRET_CONFIG", "main"));
        frames[16] = frame("io.traqen.javaindex.Main", "main");
        assertEquals("java.io.IOException\n", render(new IOException("secret"), frames));
        frames[15] = frame("java.util.HashMap", "newNode");
        assertEquals("java.io.IOException\n\tat java.util.HashMap.newNode(Unknown Source)\n",
                render(new IOException("secret"), frames));
    }
}
