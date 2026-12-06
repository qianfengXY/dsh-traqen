package io.traqen.javaindex;

import com.fasterxml.jackson.databind.JsonNode;
import com.fasterxml.jackson.databind.ObjectMapper;
import com.github.javaparser.JavaParser;
import org.junit.jupiter.api.Test;
import static org.junit.jupiter.api.Assertions.*;

class FileFactsMemberTest {
    private JsonNode facts(String source) {
        return new ObjectMapper().valueToTree(FileFacts.facts(new JavaParser().parse(source).getResult().orElseThrow()));
    }
    @Test void addingUnreferencedMethodDoesNotChangeExistingMethodDependenciesOrTypeSchema() {
        JsonNode before=facts("package p; class C { int one(){return 1;} }");
        JsonNode after=facts("package p; import p.Unused; class C { int one(){return 1;} @Deprecated int two(){return 2;} }");
        assertNotEquals(before.path("apiSha256"),after.path("apiSha256"));
        for(String field:new String[]{"headerSha256","schemaSha256"})
            assertEquals(before.path("semanticTypes").path("p.C").path(field),after.path("semanticTypes").path("p.C").path(field));
        assertEquals(before.path("methods").get(0).path("usedNames"),after.path("methods").get(0).path("usedNames"));
        assertEquals(before.path("methods").get(0).path("sha256"),after.path("methods").get(0).path("sha256"));
    }
    @Test void fieldMetadataSeparatesReferencedMembersAndClassAnnotations() {
        JsonNode before=facts("package p; class C { int used=1; int spare=2; int one(){return used;} }");
        JsonNode after=facts("package p; @Deprecated class C { int used=1; int spare=3; int one(){return used;} }");
        JsonNode a=before.path("semanticTypes").path("p.C"),b=after.path("semanticTypes").path("p.C");
        assertEquals(a.path("fields").path("used"),b.path("fields").path("used"));
        assertNotEquals(a.path("fields").path("spare"),b.path("fields").path("spare"));
        assertNotEquals(a.path("headerSha256"),b.path("headerSha256"));
        assertTrue(before.path("methods").get(0).path("usedNames").toString().contains("used"));
        assertFalse(before.path("methods").get(0).path("usedNames").toString().contains("spare"));
    }
}
