package io.traqen.javaindex;

import com.sun.nio.file.ExtendedOpenOption;
import org.junit.jupiter.api.Test;
import org.junit.jupiter.api.io.TempDir;
import java.io.InterruptedIOException;
import java.nio.channels.FileChannel;
import java.nio.file.*;
import java.util.HashSet;
import java.util.Set;
import java.util.concurrent.*;
import java.util.concurrent.atomic.AtomicInteger;
import static org.junit.jupiter.api.Assertions.*;

final class AtomicOutputTest {
    @TempDir Path root;

    @Test void transientDenialRetriesAtomicEntryWithoutMutatingLinkedSource() throws Exception {
        Path original = root.resolve("source.json"), output = root.resolve("output.json"), temporary = root.resolve("new.json");
        Files.writeString(original, "old"); Files.createLink(output, original); Files.writeString(temporary, "new");
        AtomicInteger calls = new AtomicInteger();
        AtomicOutput.replace(temporary, output, (from, to) -> {
            if (calls.incrementAndGet() < 3) throw new AccessDeniedException("owned synthetic output");
            Files.move(from, to, StandardCopyOption.ATOMIC_MOVE, StandardCopyOption.REPLACE_EXISTING);
        });
        assertEquals(3, calls.get()); assertEquals("new", Files.readString(output));
        assertEquals("old", Files.readString(original)); assertFalse(Files.isSameFile(original, output));
    }

    @Test void permanentDenialHasFixedBoundAndPreservesBothFiles() throws Exception {
        Path source = root.resolve("new.json"), output = root.resolve("output.json");
        Files.writeString(source, "new"); Files.writeString(output, "old"); AtomicInteger calls = new AtomicInteger();
        assertThrows(AccessDeniedException.class, () -> AtomicOutput.replace(source, output, (from, to) -> {
            calls.incrementAndGet(); throw new AccessDeniedException("owned synthetic denial");
        }));
        assertEquals(AtomicOutput.ATTEMPTS, calls.get()); assertEquals("new", Files.readString(source));
        assertEquals("old", Files.readString(output));
    }

    @Test void unsupportedAtomicMoveNeverDowngradesInsideRetryHelper() throws Exception {
        AtomicInteger calls = new AtomicInteger();
        assertThrows(AtomicMoveNotSupportedException.class, () -> AtomicOutput.replace(root.resolve("new"), root.resolve("out"), (from, to) -> {
            calls.incrementAndGet(); throw new AtomicMoveNotSupportedException("owned", "owned", "synthetic unsupported atomic move");
        }));
        assertEquals(1, calls.get());
    }

    @Test void interruptionRemainsVisibleAndDoesNotRetryOrReplace() throws Exception {
        AtomicInteger calls = new AtomicInteger(); Thread.currentThread().interrupt();
        try {
            assertThrows(InterruptedIOException.class, () -> AtomicOutput.replace(root.resolve("new"), root.resolve("out"), (from, to) -> {
                calls.incrementAndGet(); throw new AccessDeniedException("owned synthetic denial");
            }));
            assertEquals(1, calls.get()); assertTrue(Thread.currentThread().isInterrupted());
        } finally { Thread.interrupted(); }
    }

    @Test void realOpenHandleKeepsWindowsNegativeControlAndPosixReplacementSemantics() throws Exception {
        Path output = root.resolve("output.json"), control = root.resolve("control.json"), source = root.resolve("new.json");
        Files.writeString(output, "old"); Files.writeString(control, "control"); Files.writeString(source, "new");
        boolean windows = System.getProperty("os.name").startsWith("Windows");
        Set<OpenOption> options = new HashSet<>(); options.add(StandardOpenOption.READ);
        if (windows) options.add(ExtendedOpenOption.NOSHARE_DELETE);
        ScheduledExecutorService closer = Executors.newSingleThreadScheduledExecutor();
        try (FileChannel held = FileChannel.open(output, options)) {
            if (windows) assertThrows(AccessDeniedException.class, () -> Files.move(control, output,
                    StandardCopyOption.ATOMIC_MOVE, StandardCopyOption.REPLACE_EXISTING));
            Future<?> released = closer.schedule(() -> {
                try { held.close(); } catch (Exception error) { throw new CompletionException(error); }
            }, 60, TimeUnit.MILLISECONDS);
            AtomicOutput.replace(source, output);
            assertEquals("new", Files.readString(output)); released.get(2, TimeUnit.SECONDS);
        } finally {
            closer.shutdownNow(); assertTrue(closer.awaitTermination(2, TimeUnit.SECONDS));
        }
    }
}
