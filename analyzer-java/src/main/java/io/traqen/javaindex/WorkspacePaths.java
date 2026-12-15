package io.traqen.javaindex;

import java.io.IOException;
import java.nio.file.*;
import java.nio.file.attribute.BasicFileAttributes;

/** Keep the original path for link checks; real paths alone can hide links. */
final class WorkspacePaths {
    private WorkspacePaths() { }

    enum Reason { OUTSIDE, LINK, CORPUS, SOURCE, INPUT, COLLISION, CHECKPOINT, VERIFY }

    static final class Failure extends IOException {
        final Reason reason;
        Failure(Reason reason, String message) { super(message); this.reason = reason; }
    }

    // Windows TEMP commonly contains an 8.3 component. Expand existing names,
    // never following an unchecked link/junction, and preserve the missing suffix.
    static Path absolute(Path value, String label) throws IOException {
        Path path = value.toAbsolutePath().normalize();
        if (!path.getFileSystem().getSeparator().equals("\\")) return path;
        Path existing = path.getRoot();
        try {
            for (Path part : path) {
                Path next = existing.resolve(part);
                BasicFileAttributes attrs;
                try { attrs = Files.readAttributes(next, BasicFileAttributes.class, LinkOption.NOFOLLOW_LINKS); }
                catch (NoSuchFileException missing) { break; }
                if (attrs.isSymbolicLink() || attrs.isOther())
                    throw new Failure(Reason.LINK, label + " path must not contain symbolic links");
                existing = next;
            }
            Path real = existing.toRealPath();
            if (!real.equals(existing.toRealPath(LinkOption.NOFOLLOW_LINKS)))
                throw new Failure(Reason.LINK, label + " path must not contain symbolic links");
            return real.resolve(existing.relativize(path));
        } catch (Failure failure) { throw failure; }
        catch (IOException unavailable) { throw new Failure(Reason.VERIFY, "Cannot verify path"); }
    }
}
