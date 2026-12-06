package io.traqen.javaindex;

import com.fasterxml.jackson.databind.*;
import com.networknt.schema.*;
import java.nio.file.*;
import java.util.*;
import org.junit.jupiter.api.Test;
import static org.junit.jupiter.api.Assertions.*;

/** Fixtures are source text only; neither Spring nor a sample application is executed. */
class JpaDataOperationsTest {
    static final ObjectMapper JSON = new ObjectMapper();
    static Path fixture(Map<String, String> extra, String body) throws Exception {
        Path base = Path.of("target/tmp").toAbsolutePath(); Files.createDirectories(base);
        Path root = Files.createTempDirectory(base, "jpa-");
        var files = new TreeMap<>(Map.of(
                "demo.Person", "package demo; @jakarta.persistence.MappedSuperclass class Person { @jakarta.persistence.Id Long id; @jakarta.persistence.Column(name=\"last_name\") String lastName; }",
                "demo.Owner", "package demo; @jakarta.persistence.Entity @jakarta.persistence.Table(name=\"owners\") class Owner extends Person { @jakarta.persistence.OneToMany @jakarta.persistence.JoinColumn(name=\"owner_id\") java.util.List<Pet> pets; }",
                "demo.Pet", "package demo; import javax.persistence.*; @Entity class Pet { @Id Long id; @ManyToOne @JoinColumn(name=\"owner_id\") Owner owner; }",
                "demo.OwnerRepository", "package demo; import org.springframework.data.jpa.repository.JpaRepository; interface OwnerRepository extends JpaRepository<Owner,Long> {}",
                "demo.Controller", "package demo; @org.springframework.web.bind.annotation.RestController class Controller { OwnerRepository owners; @org.springframework.web.bind.annotation.PostMapping(\"/owners/new\") void create() {" + body + "} }"));
        files.putAll(extra);
        for (var entry : files.entrySet()) put(root, "src/main/java/" + entry.getKey().replace('.', '/') + ".java", entry.getValue());
        return root;
    }
    static void put(Path root, String file, String text) throws Exception {
        Path path = root.resolve(file); Files.createDirectories(path.getParent()); Files.writeString(path, text);
    }
    static Map<String, Object> result(Path root) throws Exception {
        var roots = List.of("src/main/java");
        return CallChainAnalyzer.analyze(root, roots, List.of(), JavaHttpAnalyzer.analyze(root, roots, "https://example.invalid/jpa.git", "0".repeat(40)),
                FrameworkRules.none(), List.of(), List.of(), true, true, false).document();
    }
    static JsonNode analyze(Path root) throws Exception { return JSON.valueToTree(result(root)); }
    static JsonNode node(JsonNode doc, String id) {
        for (var n : doc.path("nodes")) if (n.path("id").asText().equals(id)) return n;
        throw new AssertionError("Missing " + id + " in " + doc);
    }
    static List<JsonNode> edges(JsonNode doc, String kind) {
        List<JsonNode> result = new ArrayList<>(); for (var e : doc.path("edges")) if (e.path("kind").asText().equals(kind)) result.add(e); return result;
    }
    static void valid(JsonNode doc) throws Exception {
        var schema = JsonSchemaFactory.getInstance(SpecVersion.VersionFlag.V202012).getSchema(JSON.readTree(Files.readAllBytes(Path.of("../contract/traqen-index.schema.json"))));
        assertEquals(Set.of(), schema.validate(doc));
        var ids = new HashSet<String>(); doc.path("nodes").forEach(n -> assertTrue(ids.add(n.path("id").asText())));
        doc.path("edges").forEach(e -> { assertTrue(ids.contains(e.path("from").asText())); assertTrue(ids.contains(e.path("to").asText())); });
    }
    @Test void entityNamesRelationshipsAndMappedSuperclassesAreContentOnly() throws Exception {
        Path root = fixture(Map.of("demo.HTTPAuditEvent", "package demo; import jakarta.persistence.*; @Entity class HTTPAuditEvent {}",
                "demo.Address", "package demo; @javax.persistence.Embeddable class Address {}",
                "demo.Named", "package demo; @jakarta.persistence.Entity(name=\"AuditLog\") class Named {}",
                "other.Fake", "package other; @interface Entity {} @Entity class Fake {}"), "owners.save(new Owner());");
        JsonNode doc = analyze(root);
        assertEquals(Set.of("table:owners", "table:pet", "table:http_audit_event", "table:audit_log"),
                new HashSet<>(java.util.stream.StreamSupport.stream(doc.path("nodes").spliterator(), false).filter(n -> n.path("kind").asText().equals("table")).map(n -> n.path("id").asText()).toList()));
        var relation = node(doc, "table:owners").path("jpaEntities").get(0).path("relationships").get(0);
        assertEquals("table:pet", relation.path("targetTable").asText()); assertTrue(relation.path("joinColumn").asText().contains("owner_id"));
        assertEquals("spring-boot-default-snake-case", node(doc, "table:pet").path("jpaEntities").get(0).path("naming").asText());
        assertEquals(1, edges(doc, "accesses").size()); valid(doc);
        assertArrayEquals(IndexDocument.bytes(result(root)), IndexDocument.bytes(result(root)));
    }
    @Test void genericRepositoryAncestryAndInheritedCrudUseStableEntityAndIdSignatures() throws Exception {
        Path root = fixture(Map.of(
                "demo.Base", "package demo; interface Base<T,K> extends org.springframework.data.repository.ListCrudRepository<T,K> {}",
                "demo.Middle", "package demo; interface Middle<X> extends Base<X,Long> {}",
                "demo.OwnerRepository", "package demo; interface OwnerRepository extends Middle<Owner> {}"),
                "owners.save(new Owner()); owners.saveAll(java.util.List.of()); owners.findById(1L); owners.findAll(); owners.existsById(1L); owners.count(); owners.delete(new Owner()); owners.deleteById(1L);");
        JsonNode doc = analyze(root);
        for (String signature : List.of("save(demo.Owner)", "saveAll(java.lang.Iterable)", "findById(java.lang.Long)", "findAll()", "existsById(java.lang.Long)", "count()", "delete(demo.Owner)", "deleteById(java.lang.Long)")) {
            var n = node(doc, "dataop:demo.OwnerRepository#" + signature);
            assertEquals("spring-data-jpa", n.path("adapter").asText()); assertFalse(n.path("declared").asBoolean());
            assertEquals("table:owners", n.path("dataOperation").path("table").asText());
            assertEquals(signature.startsWith("save") || signature.startsWith("delete") ? "write" : "read", n.path("dataOperation").path("operation").asText());
            assertFalse(n.path("dataOperation").has("sql"));
        }
        assertEquals("id", node(doc, "dataop:demo.OwnerRepository#findById(java.lang.Long)").path("dataOperation").path("conditions").get(0).path("field").asText());
        assertEquals(8, edges(doc, "accesses").size()); valid(doc);
    }
    @Test void derivedQueriesReuseDeclaredSymbolsAndMapInheritedColumns() throws Exception {
        Path root = fixture(Map.of("demo.OwnerRepository", """
                package demo;
                interface OwnerRepository extends org.springframework.data.jpa.repository.JpaRepository<Owner,Long> {
                  java.util.List<Owner> findByLastNameStartingWith(String name);
                  long countByLastName(String name);
                  boolean existsByLastName(String name);
                  void deleteByLastName(String name);
                  Owner findByUnknown(String value);
                  Owner findByLastNameOrId(String name,Long id);
                }
                """), "owners.findByLastNameStartingWith(\"A\"); owners.countByLastName(\"A\"); owners.existsByLastName(\"A\"); owners.deleteByLastName(\"A\");");
        JsonNode doc = analyze(root);
        var fact = node(doc, "java:demo.OwnerRepository#findByLastNameStartingWith(java.lang.String)").path("dataOperation");
        assertEquals("last_name", fact.path("conditions").get(0).path("column").asText()); assertEquals("starts with", fact.path("conditions").get(0).path("op").asText());
        assertTrue(fact.path("conditionsComplete").asBoolean());
        assertEquals("count", node(doc, "java:demo.OwnerRepository#countByLastName(java.lang.String)").path("dataOperation").path("verb").asText());
        assertFalse(node(doc, "java:demo.OwnerRepository#findByUnknown(java.lang.String)").path("dataOperation").path("conditionsComplete").asBoolean());
        assertEquals(0, node(doc, "java:demo.OwnerRepository#findByLastNameOrId(java.lang.String,java.lang.Long)").path("dataOperation").path("conditions").size()); valid(doc);
    }
    @Test void jpqlNativeAndUnresolvedQueriesRetainOriginalTextWithoutInventingSql() throws Exception {
        Path root = fixture(Map.of("demo.OwnerRepository", """
                package demo;
                import org.springframework.data.jpa.repository.*;
                interface OwnerRepository extends JpaRepository<Owner,Long> {
                  @Query("select o from Owner o where o.lastName = :name") Owner lookup(String name);
                  @Query(value="update owners set last_name = :name", nativeQuery=true) int change(String name);
                  @Query("select x from Missing x") Owner missing();
                  @Query("select x from #{#entityName} x") Owner dynamic();
                  @Query(UNKNOWN) Owner variable();
                }
                """), "owners.lookup(\"A\"); owners.change(\"A\"); owners.missing(); owners.dynamic(); owners.variable();");
        JsonNode doc = analyze(root);
        var jpql = node(doc, "java:demo.OwnerRepository#lookup(java.lang.String)").path("dataOperation");
        assertEquals("select o from Owner o where o.lastName = :name", jpql.path("query").asText()); assertEquals("jpql", jpql.path("queryLanguage").asText()); assertFalse(jpql.has("sql"));
        assertEquals("write", node(doc, "java:demo.OwnerRepository#change(java.lang.String)").path("dataOperation").path("operation").asText());
        assertEquals(2, edges(doc, "accesses").size());
        assertEquals(3, java.util.stream.StreamSupport.stream(doc.path("diagnostics").spliterator(), false).filter(d -> d.path("code").asText().equals("JPA_QUERY_UNRESOLVED")).count()); valid(doc);
    }
    @Test void queryLiteralsCommentsAndRelationshipJoinsDoNotInventTables() throws Exception {
        Path root = fixture(Map.of("demo.OwnerRepository", """
                package demo; import org.springframework.data.jpa.repository.*;
                interface OwnerRepository extends JpaRepository<Owner,Long> {
                  @Query("select o from Owner o join fetch o.pets p where p.id = :id") Owner joined(Long id);
                  @Query(value="select * from owners where last_name = 'from imaginary' /* join phantom */", nativeQuery=true) Owner literal();
                  @Query("select o from Owner o, Pet p") Owner comma();
                }
                """), "owners.joined(1L); owners.literal(); owners.comma();");
        JsonNode doc = analyze(root);
        assertEquals(List.of("table:owners", "table:pet"), JSON.convertValue(node(doc, "java:demo.OwnerRepository#joined(java.lang.Long)").path("dataOperation").path("queryTables"), List.class));
        assertEquals(List.of("table:owners"), JSON.convertValue(node(doc, "java:demo.OwnerRepository#literal()").path("dataOperation").path("queryTables"), List.class));
        assertEquals(3, edges(doc, "accesses").size());
        assertFalse(doc.path("nodes").toString().contains("table:imaginary")); assertFalse(doc.path("nodes").toString().contains("table:phantom")); valid(doc);
    }
    @Test void repositoryMarkerAndAmbiguousOverloadsDoNotInventInheritedMethods() throws Exception {
        Path root = fixture(Map.of("demo.OwnerRepository", """
                package demo;
                interface OwnerRepository extends org.springframework.data.repository.Repository<Owner,Long> {
                  Owner findByLastName(String name);
                  Owner findByLastName(Long id);
                }
                """), "owners.save(new Owner()); owners.findByLastName(unknown);");
        JsonNode doc = analyze(root);
        assertFalse(doc.path("nodes").toString().contains("dataop:"));
        assertTrue(doc.path("diagnostics").toString().contains("JPA_REPOSITORY_AMBIGUOUS")); valid(doc);
    }
    @Test void repositoryNamesAloneAndShadowedReceiversNeverProduceOperations() throws Exception {
        Path root = fixture(Map.of("demo.UnrelatedRepository", "package demo; interface UnrelatedRepository { Owner save(Owner o); }"),
                "UnrelatedRepository owners=null; owners.save(new Owner());");
        JsonNode doc = analyze(root);
        assertEquals(0, edges(doc, "accesses").size()); valid(doc);
    }
    @Test void localAnnotationsAndSharedGenericDeclarationsAreNotMisattributed() throws Exception {
        Path root = fixture(Map.of(
                "other.FalseEntity", "package other; import jakarta.persistence.*; @interface Entity {} @Entity class FalseEntity {}",
                "demo.Base", "package demo; interface Base<T> extends org.springframework.data.repository.CrudRepository<T,Long> { T findById(Long id); }",
                "demo.OwnerRepository", "package demo; interface OwnerRepository extends Base<Owner> {}",
                "demo.PetRepository", "package demo; interface PetRepository extends Base<Pet> {}",
                "demo.Other", "package demo; class Other { PetRepository pets; void run() { pets.findById(1L); } }"), "owners.findById(1L);");
        JsonNode doc = analyze(root);
        assertFalse(doc.path("nodes").toString().contains("table:false_entity"));
        assertFalse(node(doc, "java:demo.Base#findById(java.lang.Long)").has("dataOperation"));
        assertEquals(0, edges(doc, "accesses").size());
        assertTrue(doc.path("diagnostics").toString().contains("Shared generic repository declaration")); valid(doc);
    }
    @Test void missingTableNameAndOverloadsStayDiagnosticOnly() throws Exception {
        Path root = fixture(Map.of("demo.Owner", "package demo; @jakarta.persistence.Entity @jakarta.persistence.Table(name=UNKNOWN) class Owner {}"), "owners.save(new Owner());");
        JsonNode doc = analyze(root);
        assertTrue(doc.path("diagnostics").toString().contains("JPA_TABLE_UNRESOLVED")); assertEquals(0, edges(doc, "accesses").size()); valid(doc);
    }
}
