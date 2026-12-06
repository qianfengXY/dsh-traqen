package io.traqen.javaindex;

import java.io.IOException;
import java.nio.charset.StandardCharsets;
import java.nio.file.*;
import java.security.MessageDigest;
import java.util.*;
import org.junit.jupiter.api.Test;
import static org.junit.jupiter.api.Assertions.*;

class LombokConfigurationTest {
    private static Path workspace() throws IOException {
        Path parent = Path.of("target/tmp");
        Files.createDirectories(parent);
        return Files.createTempDirectory(parent, "lombok-config-").toAbsolutePath();
    }
    private static Path source(Path root, String name) throws IOException {
        Path file = root.resolve(name);
        Files.createDirectories(file.getParent());
        Files.writeString(file, "class Fixture {}\n");
        return file;
    }
    private static Path config(Path directory, String text) throws IOException {
        Files.createDirectories(directory);
        return Files.writeString(directory.resolve("lombok.config"), text);
    }
    private static String hash(byte[] bytes) throws Exception {
        return HexFormat.of().formatHex(MessageDigest.getInstance("SHA-256").digest(bytes));
    }
    private static List<String> sourceFiles(LombokConfiguration configuration) {
        return configuration.sources().stream().map(entry -> (String) entry.get("file")).toList();
    }

    @Test void defaultsAreAbsentAndNeverReadAboveRepositoryRoot() throws Exception {
        Path parent = workspace(), root = parent.resolve("repo");
        config(parent, "lombok.accessors.chain = true\nlombok.log.fieldName = outside\n");
        Path file = source(root, "src/Fixture.java");
        LombokConfiguration configuration = new LombokConfiguration(root);
        LombokConfiguration.Settings settings = configuration.forSource(file);
        assertTrue(settings.valid());
        assertEquals(Optional.empty(), settings.booleanValue("lombok.accessors.chain"));
        assertEquals(Optional.empty(), settings.booleanValue("lombok.accessors.fluent"));
        assertEquals(Optional.empty(), settings.booleanValue("lombok.log.fieldIsStatic"));
        assertEquals(Optional.empty(), settings.booleanValue("config.stopBubbling"));
        assertEquals("log", settings.logFieldName());
        assertEquals(List.of(), settings.prefixes());
        assertEquals(List.of(), settings.problems());
        assertEquals(List.of(), configuration.sources());
    }

    @Test void nearestConfigurationWinsAndUnspecifiedKeysStillInherit() throws Exception {
        Path root = workspace(), file = source(root, "module/src/Fixture.java");
        config(root, "lombok.accessors.chain = true\nlombok.accessors.fluent = false\n"
                + "lombok.log.fieldName = parentLog\nlombok.log.fieldIsStatic = true\n");
        config(root.resolve("module"), "lombok.accessors.chain = false\nlombok.log.fieldName = moduleLog\n");
        config(file.getParent(), "lombok.log.fieldIsStatic = false\n");
        LombokConfiguration configuration = new LombokConfiguration(root);
        LombokConfiguration.Settings settings = configuration.forSource(root.relativize(file));
        assertTrue(settings.valid());
        assertEquals(Optional.of(false), settings.booleanValue("lombok.accessors.chain"));
        assertEquals(Optional.of(false), settings.booleanValue("lombok.accessors.fluent"));
        assertEquals(Optional.of(false), settings.booleanValue("lombok.log.fieldIsStatic"));
        assertEquals("moduleLog", settings.logFieldName());
        assertEquals(List.of("lombok.config", "module/lombok.config", "module/src/lombok.config"), sourceFiles(configuration));
    }

    @Test void trueStopPreventsEvenInspectingParentConfiguration() throws Exception {
        Path root = workspace(), file = source(root, "module/Fixture.java");
        Path missingTarget = root.resolve("not-authorized");
        Files.createSymbolicLink(root.resolve("lombok.config"), missingTarget);
        config(file.getParent(), "config.stopBubbling = true\nlombok.accessors.chain = true\n");
        LombokConfiguration configuration = new LombokConfiguration(root);
        LombokConfiguration.Settings settings = configuration.forSource(file);
        assertTrue(settings.valid());
        assertEquals(Optional.of(true), settings.booleanValue("config.stopBubbling"));
        assertEquals(Optional.of(true), settings.booleanValue("lombok.accessors.chain"));
        assertEquals(List.of("module/lombok.config"), sourceFiles(configuration));
    }

    @Test void finalFalseOrClearStopContinuesToParents() throws Exception {
        for (String last : List.of("config.stopBubbling = FaLsE", "clear config.stopBubbling")) {
            Path root = workspace(), file = source(root, "module/Fixture.java");
            config(root, "lombok.accessors.chain = true\n");
            config(file.getParent(), "config.stopBubbling = true\n" + last + "\n");
            LombokConfiguration configuration = new LombokConfiguration(root);
            LombokConfiguration.Settings settings = configuration.forSource(file);
            assertTrue(settings.valid());
            assertEquals(Optional.of(true), settings.booleanValue("lombok.accessors.chain"));
            assertEquals(List.of("lombok.config", "module/lombok.config"), sourceFiles(configuration));
        }
    }

    @Test void clearResetsInheritedScalarsWithoutDroppingProvenance() throws Exception {
        Path root = workspace(), file = source(root, "module/Fixture.java");
        config(root, "lombok.accessors.chain = true\nlombok.accessors.fluent = true\n"
                + "lombok.log.fieldName = inherited\nlombok.log.fieldIsStatic = false\n");
        config(file.getParent(), "clear lombok.accessors.chain\nclear lombok.accessors.fluent\n"
                + "clear lombok.log.fieldName\nclear lombok.log.fieldIsStatic\n");
        LombokConfiguration configuration = new LombokConfiguration(root);
        LombokConfiguration.Settings settings = configuration.forSource(file);
        assertTrue(settings.valid());
        for (String key : List.of("lombok.accessors.chain", "lombok.accessors.fluent", "lombok.log.fieldIsStatic"))
            assertEquals(Optional.empty(), settings.booleanValue(key));
        assertEquals("log", settings.logFieldName());
        assertEquals(List.of("lombok.config", "module/lombok.config"), sourceFiles(configuration));
    }

    @Test void listAddRemoveAndDuplicatesUseLombokOrderAcrossDirectories() throws Exception {
        Path root = workspace(), file = source(root, "module/Fixture.java");
        config(root, "lombok.accessors.prefix += m_\nlombok.accessors.prefix += f_\n"
                + "lombok.accessors.prefix += old_\n");
        config(file.getParent(), "lombok.accessors.prefix -= old_\nlombok.accessors.prefix -= absent_\n"
                + "lombok.accessors.prefix += m_\nlombok.accessors.prefix += child_\n");
        LombokConfiguration.Settings settings = new LombokConfiguration(root).forSource(file);
        assertTrue(settings.valid());
        assertEquals(List.of("f_", "m_", "child_"), settings.prefixes());
    }

    @Test void equalsResetsListToOneLiteralEntryAndClearResetsToEmpty() throws Exception {
        Path root = workspace(), file = source(root, "module/Fixture.java");
        config(root, "lombok.accessors.prefix += parent_\n");
        config(file.getParent(), "lombok.accessors.prefix += discarded_\nlombok.accessors.prefix = one,two\n"
                + "lombok.accessors.prefix += last_\n");
        assertEquals(List.of("one,two", "last_"), new LombokConfiguration(root).forSource(file).prefixes());
        config(file.getParent(), "lombok.accessors.prefix += discarded_\nclear lombok.accessors.prefix\n");
        assertEquals(List.of(), new LombokConfiguration(root).forSource(file).prefixes());
        config(file.getParent(), "clear lombok.accessors.prefix\nlombok.accessors.prefix += kept_\n");
        assertEquals(List.of("kept_"), new LombokConfiguration(root).forSource(file).prefixes());
    }

    @Test void emptyPrefixIsARealListEntryAndBlankLogNameUsesDefault() throws Exception {
        Path root = workspace(), file = source(root, "Fixture.java");
        config(root, "lombok.accessors.prefix =\nlombok.log.fieldName =\n");
        LombokConfiguration.Settings settings = new LombokConfiguration(root).forSource(file);
        assertTrue(settings.valid());
        assertEquals(List.of(""), settings.prefixes());
        assertEquals("log", settings.logFieldName());
    }

    @Test void keysAndBooleansIgnoreCaseAndDuplicateScalarDeclarationsAreLastWins() throws Exception {
        Path root = workspace(), file = source(root, "Fixture.java");
        config(root, "LoMbOk.AcCeSsOrS.ChAiN = TrUe\nLOMBOK.ACCESSORS.CHAIN = FALSE\n"
                + "LOMBOK.ACCESSORS.FLUENT = FALSE\nLOMBOK.LOG.FIELDISSTATIC = tRuE\n"
                + "LOMBOK.LOG.FIELDNAME = firstLog\nlombok.log.fieldName = LastLog\n"
                + "LOMBOK.ACCESSORS.PREFIX += m_\nCLEAR LOMBOK.ACCESSORS.PREFIX\n"
                + "LoMbOk.Accessors.Prefix += M_\n");
        LombokConfiguration.Settings settings = new LombokConfiguration(root).forSource(file);
        assertTrue(settings.valid());
        assertTrue(settings.valid("LoMbOk.AcCeSsOrS.Chain"));
        assertEquals(Optional.of(false), settings.booleanValue("LOMBOK.ACCESSORS.CHAIN"));
        assertEquals(Optional.of(false), settings.booleanValue("LOMBOK.ACCESSORS.FLUENT"));
        assertEquals(Optional.of(true), settings.booleanValue("LOMBOK.LOG.FIELDISSTATIC"));
        assertEquals("LastLog", settings.logFieldName());
        assertEquals(List.of("M_"), settings.prefixes());
    }

    @Test void firstLineAndIndentedCommentsAreIgnoredButInlineHashIsLiteral() throws Exception {
        Path root = workspace(), file = source(root, "Fixture.java");
        config(root, "# first line\r\n  \t# indented\r\n \t \r\n"
                + " \tlombok.accessors.chain \t= TrUe  \r\n"
                + "lombok.accessors.prefix += m#_\r\n");
        LombokConfiguration.Settings settings = new LombokConfiguration(root).forSource(file);
        assertTrue(settings.valid());
        assertEquals(Optional.of(true), settings.booleanValue("lombok.accessors.chain"));
        assertEquals(List.of("m#_"), settings.prefixes());
        config(root, "lombok.accessors.chain = true # not a comment\n"
                + "lombok.log.fieldName = logger # not a comment\n");
        settings = new LombokConfiguration(root).forSource(file);
        assertFalse(settings.valid());
        assertFalse(settings.valid("lombok.accessors.chain"));
        assertFalse(settings.valid("lombok.log.fieldName"));
        assertEquals(Optional.empty(), settings.booleanValue("lombok.accessors.chain"));
    }

    @Test void unknownKeysAreIgnoredIncludingClearAndListOperations() throws Exception {
        Path root = workspace(), file = source(root, "Fixture.java");
        config(root, "other.flag = not-a-boolean\nother.list += arbitrary # value\n"
                + "other.list -= arbitrary\nclear other.flag\nlombok.accessors.chain = true\n");
        LombokConfiguration.Settings settings = new LombokConfiguration(root).forSource(file);
        assertTrue(settings.valid());
        assertEquals(List.of(), settings.problems());
        assertEquals(Optional.empty(), settings.booleanValue("other.flag"));
        assertFalse(settings.valid("other.flag"));
        assertEquals(Optional.of(true), settings.booleanValue("lombok.accessors.chain"));
    }

    @Test void malformedBooleansAreNotFalseAndInvalidateOnlyTheirOwnKey() throws Exception {
        for (String value : List.of("yes", "1", "", "true false", "=true", "true" + (char) 0)) {
            Path root = workspace(), file = source(root, "Fixture.java");
            config(root, "lombok.accessors.chain = " + value + "\nlombok.log.fieldName = logger\n");
            LombokConfiguration.Settings settings = new LombokConfiguration(root).forSource(file);
            assertFalse(settings.valid());
            assertFalse(settings.valid("lombok.accessors.chain"));
            assertTrue(settings.valid("lombok.log.fieldName"));
            assertEquals(Optional.empty(), settings.booleanValue("lombok.accessors.chain"));
            assertEquals("logger", settings.logFieldName());
            assertTrue(settings.problems().get(0).startsWith("lombok.config:1: invalid boolean"));
        }
    }

    @Test void scalarListOperatorsAndInvalidJavaIdentifiersAreRejected() throws Exception {
        Path root = workspace(), file = source(root, "Fixture.java");
        config(root, "lombok.accessors.chain += true\nlombok.log.fieldIsStatic -= false\n"
                + "lombok.log.fieldName = 9logger\n");
        LombokConfiguration.Settings settings = new LombokConfiguration(root).forSource(file);
        assertFalse(settings.valid());
        assertEquals(3, settings.problems().size());
        assertFalse(settings.valid("lombok.accessors.chain"));
        assertFalse(settings.valid("lombok.log.fieldIsStatic"));
        assertFalse(settings.valid("lombok.log.fieldName"));
        assertTrue(settings.valid("lombok.accessors.prefix"));
        for (String name : List.of("class", "_", "null", "true", "with space", "log.field")) {
            config(root, "lombok.log.fieldName = " + name + "\n");
            assertFalse(new LombokConfiguration(root).forSource(file).valid("lombok.log.fieldName"));
        }
        config(root, "lombok.log.fieldName = 日志$\n");
        assertEquals("日志$", new LombokConfiguration(root).forSource(file).logFieldName());
    }

    @Test void malformedSyntaxAndStopCannotSilentlyEnableInheritedDefaults() throws Exception {
        for (String line : List.of("lombok.accessors.chain true", "clear", "config.stopBubbling = maybe", "config.stopBubbling += true")) {
            Path root = workspace(), file = source(root, "module/Fixture.java");
            config(root, "lombok.accessors.chain = true\n");
            config(file.getParent(), line + "\nlombok.log.fieldName = localLog\n");
            LombokConfiguration configuration = new LombokConfiguration(root);
            LombokConfiguration.Settings settings = configuration.forSource(file);
            assertFalse(settings.valid());
            assertFalse(settings.valid("lombok.accessors.chain"));
            assertFalse(settings.valid("lombok.log.fieldName"));
            assertEquals(Optional.empty(), settings.booleanValue("lombok.accessors.chain"));
            assertEquals(List.of("module/lombok.config"), sourceFiles(configuration));
        }
    }

    @Test void importIsUnsupportedAndNeverResolvedReadOrExpanded() throws Exception {
        for (String imported : List.of("../external.config", "/not-authorized/config", "~/config", "<HOME>/config", "../archive.zip!config")) {
            Path root = workspace(), file = source(root, "module/Fixture.java");
            config(root, "lombok.accessors.chain = true\n");
            Files.writeString(root.resolve("external.config"), "lombok.accessors.chain = false\n");
            config(file.getParent(), "import " + imported + "\nlombok.accessors.chain = true\n");
            LombokConfiguration configuration = new LombokConfiguration(root);
            LombokConfiguration.Settings settings = configuration.forSource(file);
            assertFalse(settings.valid());
            assertFalse(settings.valid("lombok.accessors.chain"));
            assertFalse(settings.valid("lombok.log.fieldName"));
            assertEquals(Optional.empty(), settings.booleanValue("lombok.accessors.chain"));
            assertTrue(settings.problems().get(0).contains("unsupported import"));
            assertEquals(List.of("module/lombok.config"), sourceFiles(configuration));
        }
    }

    @Test void invalidValuesStayConservativeEvenWhenOverridden() throws Exception {
        Path root = workspace(), file = source(root, "module/Fixture.java");
        config(root, "lombok.accessors.chain = invalid\n");
        config(file.getParent(), "clear lombok.accessors.chain\nlombok.accessors.chain = true\n");
        LombokConfiguration configuration = new LombokConfiguration(root);
        LombokConfiguration.Settings settings = configuration.forSource(file);
        assertFalse(settings.valid());
        assertFalse(settings.valid("lombok.accessors.chain"));
        assertEquals(Optional.empty(), settings.booleanValue("lombok.accessors.chain"));
        assertEquals(List.of("lombok.config", "module/lombok.config"), sourceFiles(configuration));
    }

    @Test void sourcesUseSortedRelativePathsAndHashesOfExactReadBytes() throws Exception {
        Path root = workspace(), a = source(root, "a/Fixture.java"), z = source(root, "z/Fixture.java");
        byte[] parent = "# bytes include CRLF\r\nlombok.accessors.chain = true\r\n".getBytes(StandardCharsets.UTF_8);
        byte[] child = "clear lombok.accessors.chain\nlombok.accessors.prefix += é_\n".getBytes(StandardCharsets.UTF_8);
        Files.write(root.resolve("lombok.config"), parent);
        Files.write(a.getParent().resolve("lombok.config"), child);
        config(z.getParent(), "config.stopBubbling = true\n");
        LombokConfiguration configuration = new LombokConfiguration(root);
        configuration.forSource(z);
        assertEquals(Optional.empty(), configuration.forSource(a).booleanValue("lombok.accessors.chain"));
        List<Map<String, Object>> sources = configuration.sources();
        assertEquals(List.of("a/lombok.config", "lombok.config", "z/lombok.config"), sourceFiles(configuration));
        assertEquals(hash(child), sources.get(0).get("sha256"));
        assertEquals(hash(parent), sources.get(1).get("sha256"));
        assertEquals(Set.of("file", "sha256"), sources.get(0).keySet());
        configuration.forSource(a);
        assertEquals(sources, configuration.sources());
        assertThrows(UnsupportedOperationException.class, () -> sources.clear());
        assertThrows(UnsupportedOperationException.class, () -> sources.get(0).put("file", "changed"));
    }

    @Test void configurationBytesAreAnInvocationLocalSnapshot() throws Exception {
        Path root = workspace(), file = source(root, "Fixture.java");
        Path config = config(root, "lombok.accessors.chain = true\n");
        LombokConfiguration configuration = new LombokConfiguration(root);
        assertEquals(Optional.of(true), configuration.forSource(file).booleanValue("lombok.accessors.chain"));
        List<Map<String, Object>> firstSources = configuration.sources();
        Files.writeString(config, "lombok.accessors.chain = false\n");
        assertEquals(Optional.of(true), configuration.forSource(file).booleanValue("lombok.accessors.chain"));
        assertEquals(firstSources, configuration.sources());
        assertEquals(Optional.of(false), new LombokConfiguration(root).forSource(file).booleanValue("lombok.accessors.chain"));
    }

    @Test void malformedUtf8StillHasByteHashAndCannotBecomeDefaultSettings() throws Exception {
        Path root = workspace(), file = source(root, "Fixture.java");
        byte[] invalid = {(byte) 0xc3, (byte) 0x28};
        Files.write(root.resolve("lombok.config"), invalid);
        LombokConfiguration configuration = new LombokConfiguration(root);
        LombokConfiguration.Settings settings = configuration.forSource(file);
        assertFalse(settings.valid());
        assertFalse(settings.valid("lombok.accessors.chain"));
        assertEquals(Optional.empty(), settings.booleanValue("lombok.accessors.chain"));
        assertTrue(settings.problems().get(0).contains("invalid UTF-8"));
        assertEquals(hash(invalid), configuration.sources().get(0).get("sha256"));
    }

    @Test void sourcesOutsideRootAreRejectedWithoutReadingAnyConfiguration() throws Exception {
        Path parent = workspace(), root = parent.resolve("repo"), outside = source(parent, "outside/Fixture.java");
        source(root, "Fixture.java");
        config(parent, "lombok.accessors.chain = true\n");
        LombokConfiguration configuration = new LombokConfiguration(root);
        assertThrows(IOException.class, () -> configuration.forSource(outside));
        assertThrows(IOException.class, () -> configuration.forSource(Path.of("../outside/Fixture.java")));
        assertThrows(IOException.class, () -> configuration.forSource(root));
        assertEquals(List.of(), configuration.sources());
    }

    @Test void symlinkedConfigurationDirectorySourceAndRootAreRejected() throws Exception {
        Path parent = workspace(), root = parent.resolve("repo"), file = source(root, "src/Fixture.java");
        Path realConfig = Files.writeString(parent.resolve("real.config"), "lombok.accessors.chain = true\n");
        Files.createSymbolicLink(root.resolve("lombok.config"), realConfig);
        LombokConfiguration configuration = new LombokConfiguration(root);
        assertThrows(IOException.class, () -> configuration.forSource(file));
        assertEquals(List.of(), configuration.sources());
        Path directoryLink = root.resolve("linked-src");
        Files.createSymbolicLink(directoryLink, file.getParent());
        assertThrows(IOException.class, () -> configuration.forSource(directoryLink.resolve("Fixture.java")));
        Path sourceLink = root.resolve("Alias.java");
        Files.createSymbolicLink(sourceLink, file);
        assertThrows(IOException.class, () -> configuration.forSource(sourceLink));
        Path rootLink = parent.resolve("linked-repo");
        Files.createSymbolicLink(rootLink, root);
        assertThrows(IOException.class, () -> new LombokConfiguration(rootLink).forSource(rootLink.resolve("src/Fixture.java")));
    }

    @Test void nonRegularConfigurationIsRejectedRatherThanTreatedAsAbsent() throws Exception {
        Path root = workspace(), file = source(root, "Fixture.java");
        Files.createDirectory(root.resolve("lombok.config"));
        LombokConfiguration configuration = new LombokConfiguration(root);
        assertThrows(IOException.class, () -> configuration.forSource(file));
        assertEquals(List.of(), configuration.sources());
    }
}
