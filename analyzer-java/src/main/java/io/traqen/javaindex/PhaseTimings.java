package io.traqen.javaindex;

import java.util.*;

/** Opt-in sidecar timings: never part of the deterministic graph document. */
final class PhaseTimings {
    private static final ThreadLocal<Map<String, Long>> ACTIVE = new ThreadLocal<>();
    private PhaseTimings() { }
    static void begin() { ACTIVE.set(new TreeMap<>()); }
    static long now() { return System.nanoTime(); }
    static void add(String phase, long start) {
        Map<String, Long> values = ACTIVE.get();
        if (values != null) values.merge(phase, System.nanoTime() - start, Long::sum);
    }
    static Map<String, Object> finish() {
        Map<String, Object> result = new LinkedHashMap<>();
        Map<String, Long> values = ACTIVE.get();
        if (values != null) values.forEach((key, value) -> result.put(key, value / 1_000_000.0));
        ACTIVE.remove();
        return result;
    }
}
