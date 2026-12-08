package io.traqen.javaindex;

import com.github.javaparser.StaticJavaParser;
import java.nio.file.*;
import java.util.*;
import org.junit.jupiter.api.Test;
import static org.junit.jupiter.api.Assertions.*;

class IncrementalFactsTest {
    static Map<String,Object> facts(String text) { return FileFacts.facts(StaticJavaParser.parse(text)); }
    @Test void bodiesAreNotPublicApiButMethodsHaveContentHashes() {
        var a=facts("class A { int x(){ return 1; } }");
        var b=facts("class A { int x(){ return 2; } }");
        assertEquals(a.get("apiSha256"),b.get("apiSha256"));
        assertNotEquals(a.get("methods"),b.get("methods"));
    }
    @Test void fieldsModifiersAndInitializersInvalidateLombokApi() {
        String a="@lombok.Data class A { private String name; }";
        for(String b:List.of("@lombok.Data class A { private Long name; }", "@lombok.Data class A { public String name; }", "@lombok.Data class A { private String title; }", "@lombok.Data class A { private String name = \"x\"; }"))
            assertNotEquals(facts(a).get("apiSha256"),facts(b).get("apiSha256"));
    }
    @Test void persistenceSpringAndTestAnnotationsAreApi() {
        for(String annotation:List.of("jakarta.persistence.Table(name=\"a\")", "jakarta.persistence.Column(name=\"a\")", "org.springframework.web.bind.annotation.GetMapping(\"/a\")", "org.junit.jupiter.api.Test")) {
            String source="class A { @"+annotation+" void run(){} }";
            assertNotEquals(facts(source).get("apiSha256"),facts(source.replace("@"+annotation,"")).get("apiSha256"));
        }
    }
    @Test void importsAreSeparateAndUnresolvedNamesAreRetained() {
        var a=facts("import a.B; class A { void run(){ Missing.unknown(x.field); } }");
        var b=facts("import b.B; class A { void run(){ Missing.unknown(x.field); } }");
        assertEquals(a.get("apiSha256"),b.get("apiSha256"));
        assertNotEquals(a.get("importsSha256"),b.get("importsSha256"));
        assertTrue(((List<?>)a.get("usedNames")).containsAll(List.of("Missing","unknown","field")));
    }
    @Test void hierarchyGenericAndMethodSignaturesAreApi() {
        var a=facts("class A<T> extends Base implements I { void x(int i){} }");
        for(String b:List.of("class A<T> extends Other implements I { void x(int i){} }", "class A<T> extends Base implements I { void x(long i){} }", "class A<X> extends Base implements I { void x(int i){} }"))
            assertNotEquals(a.get("apiSha256"),facts(b).get("apiSha256"));
        assertTrue(((List<?>)a.get("parents")).containsAll(List.of("Base","I")));
    }
    @Test void commentsAndLineShiftsDoNotAlterFingerprints() {
        var a=facts("class A { int x(){ return 1; } }");
        var b=facts("// shifted\n\nclass A { /*comment*/ int x(){ return 1; } }");
        assertEquals(a.get("apiSha256"),b.get("apiSha256"));
        var am=(Map<?,?>)((List<?>)a.get("methods")).get(0);
        var bm=(Map<?,?>)((List<?>)b.get("methods")).get(0);
        assertEquals(am.get("sha256"),bm.get("sha256"));assertNotEquals(am.get("startLine"),bm.get("startLine"));
    }
    @Test void anonymousAndLocalClassesFailClosedToReanalysis() {
        assertEquals(false,facts("class A { Object x(){ return new Runnable(){ public void run(){} }; } }").get("cacheable"));
        assertEquals(false,facts("class A { void x(){ class Local {} } }").get("cacheable"));
        assertEquals(true,facts("class A { static class Nested { void x(){} } }").get("cacheable"));
    }
    @Test void unchangedInterfaceStillRecomputesUncachedImplementationDispatch() throws Exception {
        Path root=JpaDataOperationsTest.fixture(Map.of("demo.Service","package demo; interface Service { void run(); }",
                "demo.ServiceImpl","package demo; class ServiceImpl implements Service { public void run() { Runnable r = new Runnable(){ public void run(){} }; } }"),"owners.save(new Owner());");
        Path checkpoint=root.resolveSibling(root.getFileName()+"-raw.json"),selected=root.resolveSibling(root.getFileName()+"-selected.json");
        try {
            AnalysisReuse.begin(null,null,checkpoint);var original=JpaDataOperationsTest.result(root);AnalysisReuse.finish();
            List<String> files;try(var walk=Files.walk(root)){files=walk.filter(f->f.toString().endsWith(".java")&&!f.toString().endsWith("ServiceImpl.java")).map(f->root.relativize(f).toString().replace(java.io.File.separatorChar,'/')).sorted().toList();}
            Files.writeString(selected,new com.fasterxml.jackson.databind.ObjectMapper().writeValueAsString(files));
            AnalysisReuse.begin(checkpoint,selected,null);var cached=JpaDataOperationsTest.result(root);AnalysisReuse.finish();
            assertArrayEquals(IndexDocument.bytes(original),IndexDocument.bytes(cached));
        } finally {AnalysisReuse.clear();}
    }
    @Test void rawCheckpointRoundTripPreservesWholeGraphBytes() throws Exception {
        Path root=JpaDataOperationsTest.fixture(Map.of(),"owners.save(new Owner());");
        Path checkpoint=root.resolveSibling(root.getFileName()+"-raw.json"), selected=root.resolveSibling(root.getFileName()+"-selected.json");
        try {
            AnalysisReuse.begin(null,null,checkpoint);
            var original=JpaDataOperationsTest.result(root);AnalysisReuse.finish();
            List<String> files;
            try(var walk=Files.walk(root)){files=walk.filter(f->f.toString().endsWith(".java")).map(f->root.relativize(f).toString().replace(java.io.File.separatorChar,'/')).sorted().toList();}
            Files.writeString(selected,new com.fasterxml.jackson.databind.ObjectMapper().writeValueAsString(files));
            AnalysisReuse.begin(checkpoint,selected,null);
            var cached=JpaDataOperationsTest.result(root);AnalysisReuse.finish();
            assertArrayEquals(IndexDocument.bytes(original),IndexDocument.bytes(cached));
        } finally {AnalysisReuse.clear();}
    }
}
