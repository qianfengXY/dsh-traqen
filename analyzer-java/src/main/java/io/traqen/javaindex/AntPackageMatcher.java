package io.traqen.javaindex;

import java.util.Arrays;
import java.util.Objects;
import java.util.regex.Pattern;

/**
 * Case-sensitive Ant matching with Spring's default tokenization and '.' separator.
 * '*' and '?' are segment-local; an entire '**' segment matches zero or more segments.
 * URI templates and escapes are deliberately rejected instead of approximated.
 */
public final class AntPackageMatcher {
    private AntPackageMatcher() { }

    public static void validatePattern(String pattern) {
        Objects.requireNonNull(pattern, "pattern");
        if (pattern.indexOf('{') >= 0 || pattern.indexOf('}') >= 0 || pattern.indexOf('\\') >= 0
                || pattern.indexOf('/') >= 0 || pattern.chars().anyMatch(Character::isISOControl)) {
            throw new IllegalArgumentException("Only literal package segments, '*', '**' and '?' are supported");
        }
    }

    public static boolean matches(String pattern, String packageName) {
        validatePattern(pattern);
        Objects.requireNonNull(packageName, "packageName");
        // AntPathMatcher requires both inputs to agree on an initial separator.
        if (pattern.startsWith(".") != packageName.startsWith(".")) return false;
        String[] patterns = tokenize(pattern);
        String[] parts = tokenize(packageName);
        int patternStart = 0, patternEnd = patterns.length - 1;
        int partStart = 0, partEnd = parts.length - 1;

        while (patternStart <= patternEnd && partStart <= partEnd) {
            if (patterns[patternStart].equals("**")) break;
            if (!segmentMatches(patterns[patternStart], parts[partStart])) return false;
            patternStart++;
            partStart++;
        }
        if (partStart > partEnd) {
            if (patternStart > patternEnd) return pattern.endsWith(".") == packageName.endsWith(".");
            if (patternStart == patternEnd && patterns[patternStart].equals("*") && packageName.endsWith(".")) return true;
            return onlyDoubleStars(patterns, patternStart, patternEnd);
        }
        if (patternStart > patternEnd) return false;

        while (patternStart <= patternEnd && partStart <= partEnd) {
            if (patterns[patternEnd].equals("**")) break;
            if (!segmentMatches(patterns[patternEnd], parts[partEnd])) return false;
            if (patternEnd == patterns.length - 1 && pattern.endsWith(".") != packageName.endsWith(".")) return false;
            patternEnd--;
            partEnd--;
        }
        if (partStart > partEnd) return onlyDoubleStars(patterns, patternStart, patternEnd);

        while (patternStart < patternEnd && partStart <= partEnd) {
            int nextDoubleStar = patternStart + 1;
            while (nextDoubleStar <= patternEnd && !patterns[nextDoubleStar].equals("**")) nextDoubleStar++;
            if (nextDoubleStar == patternStart + 1) {
                patternStart++;
                continue;
            }
            int length = nextDoubleStar - patternStart - 1;
            int found = -1;
            search: for (int candidate = partStart; candidate + length - 1 <= partEnd; candidate++) {
                for (int offset = 0; offset < length; offset++) {
                    if (!segmentMatches(patterns[patternStart + offset + 1], parts[candidate + offset])) continue search;
                }
                found = candidate;
                break;
            }
            if (found < 0) return false;
            patternStart = nextDoubleStar;
            partStart = found + length;
        }
        return onlyDoubleStars(patterns, patternStart, patternEnd);
    }

    private static String[] tokenize(String value) {
        // Spring StringUtils.tokenizeToStringArray(..., false, true): retain whitespace,
        // ignore empty tokens (including repeated separators).
        return Arrays.stream(value.split("\\.", -1)).filter(s -> !s.isEmpty()).toArray(String[]::new);
    }

    private static boolean onlyDoubleStars(String[] patterns, int start, int end) {
        for (int i = start; i <= end; i++) if (!patterns[i].equals("**")) return false;
        return true;
    }

    private static boolean segmentMatches(String pattern, String value) {
        StringBuilder regex = new StringBuilder();
        StringBuilder literal = new StringBuilder();
        for (int i = 0; i < pattern.length(); i++) {
            char c = pattern.charAt(i);
            if (c == '*' || c == '?') {
                if (!literal.isEmpty()) {
                    regex.append(Pattern.quote(literal.toString()));
                    literal.setLength(0);
                }
                regex.append(c == '*' ? ".*" : ".");
            } else literal.append(c);
        }
        if (!literal.isEmpty()) regex.append(Pattern.quote(literal.toString()));
        return Pattern.compile(regex.toString(), Pattern.DOTALL).matcher(value).matches();
    }
}
