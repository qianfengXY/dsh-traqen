package io.traqen.javaindex;

import java.nio.file.*;
import java.util.*;
import org.junit.jupiter.api.Test;
import org.junit.jupiter.api.io.TempDir;
import static org.junit.jupiter.api.Assertions.*;

class InterfaceMappingsTest {
    @TempDir Path root;
    static final String WEB = "import org.springframework.web.bind.annotation.*; ";
    static final String API = "@RequestMapping(\"/b\") public interface BApi { @GetMapping(\"/ping\") String ping(); }";
    static final String IMPL = "@RestController class BImpl implements BApi { @Override public String ping(){return null;} }";

    String scan(String api, String impl) throws Exception {
        var roots = List.of("api/src/main/java", "impl/src/main/java");
        Files.writeString(Files.createDirectories(root.resolve(roots.get(0))).resolve("BApi.java"), "package demo; " + WEB + api);
        Files.writeString(Files.createDirectories(root.resolve(roots.get(1))).resolve("BImpl.java"), impl);
        return JavaHttpAnalyzer.analyze(root, roots, "https://example.invalid/test.git", "0".repeat(40)).toString();
    }
    @Test void issueAandB() throws Exception {
        assertTrue(scan(API, "package demo; " + WEB + "@RestController @RequestMapping(\"/a\") class AController { @GetMapping(\"/ping\") public String ping(){return null;} }").contains("http:GET /a/ping"));
        var index = scan(API, "package demo; " + WEB + IMPL);
        assertTrue(index.contains("http:GET /b/ping") && index.contains("interfaceMappings") && index.contains("java:demo.BImpl#ping()"), index);
    }
    @Test void inheritedGenericAndBinding() throws Exception {
        var index = scan("interface Parent<T> { @PostMapping(\"/x\") void save(@RequestBody T body); } public interface BApi extends Parent<String> {}",
            "package app; " + WEB + "import demo.BApi; @RestController class BImpl implements BApi { public void save(String body){} }");
        assertTrue(index.contains("http:POST /x") && index.contains("scope=parameter"), index);
    }
    @Test void independentPrecedence() throws Exception {
        assertTrue(scan(API, "package app; " + WEB + "@RequestMapping(\"/own\") " + IMPL.replace("BApi", "demo.BApi")).contains("http:GET /own/ping"));
        assertTrue(scan(API, "package demo; " + WEB + IMPL.replace("@Override", "@PutMapping(\"/own\")")).contains("http:PUT /b/own"));
    }
    @Test void failClosed() throws Exception {
        for (String extra : List.of("", "interface Other { @DeleteMapping String ping(); }")) {
            var index = scan(API + extra, "package demo; " + WEB + IMPL.replace("BApi", "BApi, Other"));
            assertTrue(index.contains("INTERFACE_MAPPING_AMBIGUOUS") && !index.contains("http:"), index);
        }
    }
    @Test void noSyntheticDefaultOrOrphan() throws Exception {
        assertFalse(scan(API.replace("String ping();", "default String ping(){return null;}"), "package demo; " + WEB + "@RestController class BImpl implements BApi {}").contains("http:"));
        assertFalse(scan(API, "package demo; class BImpl {}").contains("http:"));
    }
    @Test void twoHandlersAndOverloads() throws Exception {
        var index = scan(API.replace("String ping();", "String ping(); @DeleteMapping String ping(int x);"), "package demo; " + WEB + IMPL + IMPL.replace("BImpl", "Second"));
        assertTrue(index.contains("java:demo.BImpl#ping()") && index.contains("java:demo.Second#ping()") && !index.contains("http:DELETE"), index);
    }
}
