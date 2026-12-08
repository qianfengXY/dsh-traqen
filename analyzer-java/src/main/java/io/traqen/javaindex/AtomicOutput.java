package io.traqen.javaindex;

import java.io.IOException;
import java.io.InterruptedIOException;
import java.nio.file.AccessDeniedException;
import java.nio.file.Files;
import java.nio.file.Path;
import java.nio.file.StandardCopyOption;

/** Bounded retry of atomic entry replacement; never chmod, truncate or ignore a denied write. */
final class AtomicOutput {
    static final int ATTEMPTS = 6;
    @FunctionalInterface interface Move { void apply(Path source, Path target) throws IOException; }
    private AtomicOutput() { }

    static void replace(Path source, Path target) throws IOException {
        replace(source, target, (from, to) -> Files.move(from, to,
                StandardCopyOption.ATOMIC_MOVE, StandardCopyOption.REPLACE_EXISTING));
    }

    static void replace(Path source, Path target, Move move) throws IOException {
        for (int attempt = 0; ; attempt++) {
            try { move.apply(source, target); return; }
            catch (AccessDeniedException denied) {
                // Windows readers/scanners can briefly deny replacement of an open sidecar.
                // A permanent denial still fails closed after at most 310 ms of backoff.
                if (attempt + 1 == ATTEMPTS) throw denied;
                try { Thread.sleep(10L << attempt); }
                catch (InterruptedException interrupted) {
                    Thread.currentThread().interrupt();
                    InterruptedIOException failure = new InterruptedIOException("Atomic output replacement interrupted");
                    failure.initCause(interrupted);
                    throw failure;
                }
            }
        }
    }
}
