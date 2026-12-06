package io.traqen.javaindex;

import java.util.stream.Stream;
import org.junit.jupiter.api.Test;
import org.junit.jupiter.params.ParameterizedTest;
import org.junit.jupiter.params.provider.Arguments;
import org.junit.jupiter.params.provider.MethodSource;
import static org.junit.jupiter.api.Assertions.*;

/**
 * Frozen comparison vectors for Spring Framework 6.1.6 AntPathMatcher(".") defaults.
 * Source oracle: doMatch/tokenizePath/AntPathStringMatcher at
 * https://github.com/spring-projects/spring-framework/blob/v6.1.6/spring-core/src/main/java/org/springframework/util/AntPathMatcher.java
 * No Spring runtime dependency or downloaded build input is required.
 */
class AntPackageMatcherTest {
    // Spring tokenizes with trimTokens=false, ignoreEmptyTokens=true, is case-sensitive,
    // and checks initial/final separators. These cases intentionally include non-Java
    // package strings to exercise the matcher rather than relying on Java's grammar.
    static Stream<Arguments> springComparisonCases() {
        return Stream.of(
                Arguments.of("**.controller.admin.**", "cn.iocoder.controller.admin.wallet", true),
                Arguments.of("**.controller.admin.**", "controller.admin", true),
                Arguments.of("**.controller.admin.**", "controller.admin.wallet", true),
                Arguments.of("**.controller.admin.**", "cn.controller.admin", true),
                Arguments.of("**.controller.admin.**", "cn.controller.app", false),
                Arguments.of("**.controller.admin.**", "cn.mycontroller.admin", false),
                Arguments.of("**.controller.admin.**", "cn.controller.administrator", false),
                Arguments.of("*.controller.admin.*", "cn.controller.admin.wallet", true),
                Arguments.of("*.controller.admin.*", "cn.x.controller.admin.wallet", false),
                Arguments.of("*.controller.admin.*", "controller.admin.wallet", false),
                Arguments.of("a.*.c", "a.b.c", true),
                Arguments.of("a.*.c", "a.bb.c", true),
                Arguments.of("a.*.c", "a.b.x.c", false),
                Arguments.of("a.*.c", "a.c", false),
                Arguments.of("a.**.c", "a.c", true),
                Arguments.of("a.**.c", "a.b.c", true),
                Arguments.of("a.**.c", "a.b.d.c", true),
                Arguments.of("a.**.c", "a.b.d", false),
                Arguments.of("a.**.b.**.c", "a.b.c", true),
                Arguments.of("a.**.b.**.c", "a.x.b.y.z.c", true),
                Arguments.of("a.**.b.**.c", "a.x.b.y.z", false),
                Arguments.of("a.**.b.c.**.d", "a.b.x.b.c.q.d", true),
                Arguments.of("a.**.b.c.**.d", "a.b.x.c.q.d", false),
                Arguments.of("a.**.**.c", "a.c", true),
                Arguments.of("a.**.**.c", "a.b.c", true),
                Arguments.of("a.**", "a", true),
                Arguments.of("a.**", "a.b.c", true),
                Arguments.of("a.**", "ab", false),
                Arguments.of("**", "", true),
                Arguments.of("**", "a.b", true),
                Arguments.of("**.**", "", true),
                Arguments.of("*", "", false),
                Arguments.of("*", "a", true),
                Arguments.of("*", "a.b", false),
                Arguments.of("", "", true),
                Arguments.of("", "a", false),
                Arguments.of("a?", "ab", true),
                Arguments.of("a?", "a", false),
                Arguments.of("a?", "abc", false),
                Arguments.of("a.?", "a.b", true),
                Arguments.of("a.?", "a.bb", false),
                Arguments.of("a.?", "a.", false),
                Arguments.of("a.??", "a.bc", true),
                Arguments.of("a.b?*", "a.bx", true),
                Arguments.of("a.b?*", "a.b", false),
                Arguments.of("a.b**", "a.bxxx", true),
                Arguments.of("a.b**", "a.b.x", false),
                Arguments.of("a.***.c", "a.b.c", true),
                Arguments.of("a.***.c", "a.b.x.c", false),
                Arguments.of("a.b", "A.b", false),
                Arguments.of("a.B", "a.B", true),
                Arguments.of("a..b", "a.b", true),
                Arguments.of("a.b", "a..b", true),
                Arguments.of("a.b", "a.b.", false),
                Arguments.of("a.b.", "a.b", false),
                Arguments.of("a.b.", "a.b.", true),
                Arguments.of("a.*", "a.", true),
                Arguments.of("a.*.", "a.", true),
                Arguments.of("a.**", "a.", true),
                Arguments.of("**.a", "x.a.", false),
                Arguments.of("**.a.", "x.a", false),
                Arguments.of("**.a.", "x.a.", true),
                Arguments.of("a.**.c", "a.x.c.", false),
                Arguments.of("a.?", "a.\n", true),
                Arguments.of("a.*", "a.x\ny", true),
                Arguments.of(".a", "a", false),
                Arguments.of("a", ".a", false),
                Arguments.of(".a", ".a", true),
                Arguments.of(".**", ".a.b", true),
                Arguments.of("a. b", "a. b", true),
                Arguments.of("a.b", "a. b", false),
                Arguments.of("a.$Thing", "a.$Thing", true),
                Arguments.of("a.$Thing", "a.xThing", false),
                Arguments.of("a.c+n", "a.c+n", true),
                Arguments.of("a.c+n", "a.ccn", false));
    }

    @ParameterizedTest(name = "Spring dot Ant: {0} vs {1} = {2}")
    @MethodSource("springComparisonCases")
    void matchesSpringComparisonTable(String pattern, String name, boolean expected) {
        assertEquals(expected, AntPackageMatcher.matches(pattern, name));
    }

    @Test
    void explicitlyRejectsSpringUriTemplatesAndEscapesInsteadOfReportingCertain() {
        for (String pattern : new String[]{"a.{name}", "a.{name:[a-z]+}", "a.\\*", "a/b", "a.\nb"}) {
            assertThrows(IllegalArgumentException.class, () -> AntPackageMatcher.matches(pattern, "a.b"), pattern);
        }
    }

    @Test
    void punctuationIsLiteralRatherThanRegex() {
        assertTrue(AntPackageMatcher.matches("a.c+($)^|[]", "a.c+($)^|[]"));
        assertFalse(AntPackageMatcher.matches("a.c+($)^|[]", "a.c"));
    }
}
