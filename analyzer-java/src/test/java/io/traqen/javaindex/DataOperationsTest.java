package io.traqen.javaindex;

import com.fasterxml.jackson.databind.*;
import com.fasterxml.jackson.databind.node.*;
import com.networknt.schema.*;
import java.nio.file.*;
import java.util.*;
import org.junit.jupiter.api.Test;
import org.junit.jupiter.params.ParameterizedTest;
import org.junit.jupiter.params.provider.ValueSource;
import static org.junit.jupiter.api.Assertions.*;

/** Synthetic source is parsed only, never compiled or executed. */
class DataOperationsTest {
    private static final ObjectMapper JSON = new ObjectMapper();
    private static final String BASE = "com.baomidou.mybatisplus.core.mapper.BaseMapper";
    private static final String WRAPPER = "com.baomidou.mybatisplus.core.conditions.Wrapper";
    private static final String LAMBDA = "com.baomidou.mybatisplus.core.conditions.query.LambdaQueryWrapper";
    private static final String FUNCTION = "com.baomidou.mybatisplus.core.toolkit.support.SFunction";
    private record Fixture(Path root, Map<String, Object> document, CallChainAnalyzer.Metrics metrics) { }

    private static Fixture analyze(String body, String methods, Map<String, String> extras) throws Exception {
        Path root = Files.createTempDirectory(Path.of("../.toolchain/tmp").toAbsolutePath(), "data-operation-test-");
        Map<String, String> sources = new TreeMap<>(extras);
        sources.put("com.baomidou.mybatisplus.annotation.TableName", "package com.baomidou.mybatisplus.annotation; public @interface TableName { String value(); }");
        sources.put("com.baomidou.mybatisplus.annotation.TableField", "package com.baomidou.mybatisplus.annotation; public @interface TableField { String value() default \"\"; boolean exist() default true; }");
        sources.put("com.baomidou.mybatisplus.annotation.TableId", "package com.baomidou.mybatisplus.annotation; public @interface TableId { String value() default \"\"; }");
        for (String annotation : List.of("Select", "Insert", "Update", "Delete")) sources.put("org.apache.ibatis.annotations." + annotation,
                "package org.apache.ibatis.annotations; public @interface " + annotation + " { String[] value(); }");
        sources.put(WRAPPER, "package com.baomidou.mybatisplus.core.conditions; public class Wrapper<T> {}");
        sources.put(FUNCTION, "package com.baomidou.mybatisplus.core.toolkit.support; public interface SFunction<T,R> extends java.util.function.Function<T,R> {}");
        sources.put(LAMBDA, "package com.baomidou.mybatisplus.core.conditions.query; import " + FUNCTION + "; public class LambdaQueryWrapper<T> extends " + WRAPPER + "<T> {"
                + "public LambdaQueryWrapper<T> eq(SFunction<T,?> c,Object v){return this;}"
                + "public LambdaQueryWrapper<T> eq(boolean b,SFunction<T,?> c,Object v){return this;}"
                + "public LambdaQueryWrapper<T> like(SFunction<T,?> c,Object v){return this;}"
                + "public LambdaQueryWrapper<T> between(SFunction<T,?> c,Object a,Object b){return this;}"
                + "public LambdaQueryWrapper<T> isNull(SFunction<T,?> c){return this;}"
                + "public LambdaQueryWrapper<T> set(SFunction<T,?> c,Object v){return this;}"
                + "public LambdaQueryWrapper<T> orderByDesc(SFunction<T,?> c){return this;}"
                + "public LambdaQueryWrapper<T> last(String text){return this;}"
                + "public LambdaQueryWrapper<T> mystery(){return this;} }");
        sources.put(BASE, "package com.baomidou.mybatisplus.core.mapper; public interface BaseMapper<T> {"
                + "T selectById(java.io.Serializable id); java.util.List<T> selectByIds(java.util.Collection<? extends java.io.Serializable> idList); java.util.List<T> selectList(" + WRAPPER + "<T> queryWrapper);"
                + "T selectOne(" + WRAPPER + "<T> queryWrapper); int insert(T entity); int update(T entity," + WRAPPER + "<T> updateWrapper);"
                + "int delete(" + WRAPPER + "<T> queryWrapper); int update(T entity); int update(java.util.List<T> entities); int touch(); }");
        sources.put("demo.Entity", "package demo; @com.baomidou.mybatisplus.annotation.TableName(\"orders\") public class Entity {"
                + "@com.baomidou.mybatisplus.annotation.TableId(\"oid\") Long id;"
                + "@com.baomidou.mybatisplus.annotation.TableField(\"customer_name\") String customerName;"
                + "@com.baomidou.mybatisplus.annotation.TableField(exist=false) String transientField;"
                + "public Long getId(){return id;} public String getCustomerName(){return customerName;} public String getTransientField(){return transientField;} }");
        sources.put("demo.Mapper", "package demo; import " + LAMBDA + "; import " + WRAPPER + "; public interface Mapper extends " + BASE + "<Entity> {" + methods + "}");
        sources.put("demo.Controller", "package demo; @org.springframework.web.bind.annotation.RestController public class Controller { Mapper mapper;"
                + "@org.springframework.web.bind.annotation.GetMapping(\"/run\") public void run(){" + body + "} }");
        for (var entry : sources.entrySet()) {
            Path target = root.resolve("src/main/java/" + entry.getKey().replace('.', '/') + ".java");
            Files.createDirectories(target.getParent()); Files.writeString(target, entry.getValue());
        }
        return analyzeRoot(root);
    }
    private static Fixture analyzeRoot(Path root) throws Exception {
        List<String> roots = List.of("src/main/java");
        var result = CallChainAnalyzer.analyze(root, roots, List.of(), JavaHttpAnalyzer.analyze(root, roots, "https://example.invalid/fixture.git", "0".repeat(40)));
        return new Fixture(root, result.document(), result.metrics());
    }
    private static JsonNode tree(Fixture fixture) { return JSON.valueToTree(fixture.document()); }
    private static JsonNode node(JsonNode doc, String id) {
        for (JsonNode node : doc.path("nodes")) if (node.path("id").asText().equals(id)) return node;
        throw new AssertionError("Missing node " + id + ": " + doc);
    }
    private static JsonNode fact(Fixture fixture, String method, String parameters) {
        return node(tree(fixture), "java:demo.Mapper#" + method + "(" + parameters + ")").path("dataOperation");
    }
    private static List<JsonNode> edges(JsonNode doc, String kind) {
        List<JsonNode> result = new ArrayList<>(); for (JsonNode edge : doc.path("edges")) if (edge.path("kind").asText().equals(kind)) result.add(edge); return result;
    }
    private static void valid(JsonNode doc) throws Exception {
        var schema = JsonSchemaFactory.getInstance(SpecVersion.VersionFlag.V202012).getSchema(JSON.readTree(Files.readAllBytes(Path.of("../contract/traqen-index.schema.json"))));
        assertEquals(Set.of(), schema.validate(doc));
    }

    @Test void inheritedIdsUseDeclaredErasureAndEntitySubstitutionNotArgumentTypes() throws Exception {
        var fixture = analyze("Long id=1L; mapper.selectById(id);\n mapper.selectById((java.io.Serializable) \"x\");\n mapper.insert(new Entity());", "", Map.of());
        JsonNode doc = tree(fixture);
        JsonNode select = node(doc, "dataop:demo.Mapper#selectById(java.io.Serializable)");
        assertFalse(select.path("declared").asBoolean()); assertEquals(BASE, select.path("provider").asText());
        assertEquals("mybatis-plus", select.path("adapter").asText());
        assertEquals(JSON.readTree("[{\"column\":\"oid\",\"field\":\"id\",\"op\":\"=\",\"param\":\"id\"}]"), select.path("dataOperation").path("conditions"));
        assertTrue(select.path("dataOperation").path("conditionsComplete").asBoolean());
        JsonNode insert = node(doc, "dataop:demo.Mapper#insert(demo.Entity)");
        assertEquals("entity", insert.path("dataOperation").path("set").get(0).path("param").asText());
        assertFalse(insert.path("dataOperation").has("sql"));
        assertEquals(2, edges(doc, "calls").size(), doc.toString()); assertEquals(2, edges(doc, "accesses").size());
        assertEquals(2, edges(doc, "calls").get(1).path("evidences").size());
        for (JsonNode edge : edges(doc, "accesses")) assertTrue(edge.path("from").asText().startsWith("dataop:"));
        valid(doc);
        assertArrayEquals(IndexDocument.bytes(fixture.document()), IndexDocument.bytes(analyzeRoot(fixture.root()).document()));
    }

    @Test void selectByIdsModelsOnlyKnownFrameworkPrimaryKeyBatchPredicateInBothPaths() throws Exception {
        var fixture = analyze("java.util.Collection<java.io.Serializable> ids=null; mapper.selectByIds(ids); mapper.byIds(ids);",
                "default java.util.List<Entity> byIds(java.util.Collection<? extends java.io.Serializable> ids){return selectByIds(ids);}", Map.of());
        JsonNode doc = tree(fixture);
        JsonNode inherited = node(doc, "dataop:demo.Mapper#selectByIds(java.util.Collection)").path("dataOperation");
        JsonNode declared = fact(fixture, "byIds", "java.util.Collection");
        assertEquals(JSON.readTree("[{\"column\":\"oid\",\"field\":\"id\",\"op\":\"in\",\"param\":\"idList\"}]"), inherited.path("conditions"));
        assertEquals(JSON.readTree("[{\"column\":\"oid\",\"field\":\"id\",\"op\":\"in\",\"param\":\"ids\"}]"), declared.path("conditions"));
        assertTrue(inherited.path("conditionsComplete").asBoolean()); assertTrue(declared.path("conditionsComplete").asBoolean());
        assertFalse(inherited.has("sql")); assertFalse(declared.has("sql")); valid(doc);
    }

    @Test void missingFormalNamesUseStableExplicitPositions() {
        assertEquals("arg0", MyBatisDataOperationAdapter.formalParameterName(null, 0));
        assertEquals("arg1", MyBatisDataOperationAdapter.formalParameterName("", 1));
        assertEquals("arg2", MyBatisDataOperationAdapter.formalParameterName(" \t", 2));
        assertEquals("idList", MyBatisDataOperationAdapter.formalParameterName("idList", 0));
    }

    @Test void inheritedMethodBoundsAndVarargsKeepDeclaredErasedSignatures() throws Exception {
        var first = analyze("Integer value=1; mapper.selectNumber(value); mapper.deleteByIds(\"a\",\"b\");", "", Map.of());
        Path base = first.root().resolve("src/main/java/" + BASE.replace('.', '/') + ".java");
        Files.writeString(base, Files.readString(base).replace("int touch();", "int touch(); <P extends Number> T selectNumber(P value); int deleteByIds(java.io.Serializable... ids);"));
        JsonNode doc = tree(analyzeRoot(first.root()));
        JsonNode bound = node(doc, "dataop:demo.Mapper#selectNumber(java.lang.Number)");
        JsonNode varargs = node(doc, "dataop:demo.Mapper#deleteByIds(java.io.Serializable[])");
        assertEquals("java.lang.Number", bound.path("paramTypes").get(0).asText());
        assertEquals("ids", varargs.path("dataOperation").path("conditions").get(0).path("param").asText());
        valid(doc);
    }

    @Test void declaredMapperMethodReusesSymbolAndExtractsMappedConditionsOrderAndLimit() throws Exception {
        var fixture = analyze("mapper.byName(\"x\");", "default Entity byName(String name){return selectOne(new LambdaQueryWrapper<Entity>().eq(Entity::getCustomerName,name).orderByDesc(Entity::getId).last(\"limit 1\"));}", Map.of());
        JsonNode fact = fact(fixture, "byName", "java.lang.String");
        assertEquals("declared-wrapper", fact.path("style").asText()); assertTrue(fact.path("conditionsComplete").asBoolean());
        assertEquals("customer_name", fact.path("conditions").get(0).path("column").asText());
        assertEquals("customerName", fact.path("conditions").get(0).path("field").asText());
        assertEquals("name", fact.path("conditions").get(0).path("param").asText());
        assertEquals("desc", fact.path("orderBy").get(0).path("direction").asText()); assertEquals("1", fact.path("limit").asText());
        assertFalse(fact.has("sql"));
        assertFalse(tree(fixture).path("nodes").toString().contains("dataop:demo.Mapper#byName"));
        valid(tree(fixture));
    }

    @Test void ifPresentIsOptionalAndIncomplete() throws Exception {
        String extension = "package demo; public class WrapperX<T> extends " + LAMBDA + "<T> { public WrapperX<T> eqIfPresent(" + FUNCTION + "<T,?> c,Object v){return this;} }";
        var fixture = analyze("mapper.byName(null);", "default Entity byName(String name){return selectOne(new WrapperX<Entity>().eqIfPresent(Entity::getCustomerName,name));}", Map.of("demo.WrapperX", extension));
        JsonNode fact = fact(fixture, "byName", "java.lang.String");
        assertFalse(fact.path("conditionsComplete").asBoolean()); assertTrue(fact.path("conditions").get(0).path("optional").asBoolean());
        assertTrue(fact.path("unresolved").toString().contains("Optional condition"));
    }

    @ParameterizedTest @ValueSource(strings={"wrapper", "new LambdaQueryWrapper<Entity>().mystery()", "new Object()"})
    void outsideAndUnknownWrapperRemainConservative(String expression) throws Exception {
        var fixture = analyze("mapper.query(null);", "default Entity query(Wrapper<Entity> wrapper){return selectOne(" + expression + ");}", Map.of());
        JsonNode fact = fact(fixture, "query", WRAPPER);
        assertFalse(fact.path("conditionsComplete").asBoolean()); assertFalse(fact.has("sql"));
    }

    @Test void conditionalFlagAndIgnoredEntityFieldAreNotCertain() throws Exception {
        var fixture = analyze("mapper.query(true,\"x\");", "default Entity query(boolean active,String name){return selectOne(new LambdaQueryWrapper<Entity>().eq(active,Entity::getCustomerName,name).eq(Entity::getTransientField,name));}", Map.of());
        JsonNode fact = fact(fixture, "query", "boolean,java.lang.String");
        assertFalse(fact.path("conditionsComplete").asBoolean()); assertEquals(1, fact.path("conditions").size());
        assertTrue(fact.path("conditions").get(0).path("optional").asBoolean());
    }

    @Test void updateCapturesEntityAndWrapperSetWithoutInventedSql() throws Exception {
        var fixture = analyze("mapper.change(new Entity(),\"x\");", "default int change(Entity entity,String name){return update(entity,new LambdaQueryWrapper<Entity>().eq(Entity::getId,1L).set(Entity::getCustomerName,name));}", Map.of());
        JsonNode fact = fact(fixture, "change", "demo.Entity,java.lang.String");
        assertEquals("write", fact.path("operation").asText()); assertEquals(2, fact.path("set").size());
        assertTrue(fact.path("set").get(0).path("entity").asBoolean());
        assertEquals("customer_name", fact.path("set").get(1).path("column").asText()); assertFalse(fact.has("sql"));
    }

    @Test void inheritedExternalWrapperIsIncompleteEvenWhenOneCallPassesNull() throws Exception {
        var fixture = analyze("mapper.selectOne(null); mapper.selectOne(new " + LAMBDA + "<Entity>());", "", Map.of());
        JsonNode fact = node(tree(fixture), "dataop:demo.Mapper#selectOne(" + WRAPPER + ")").path("dataOperation");
        assertFalse(fact.path("conditionsComplete").asBoolean()); assertEquals(0, fact.path("conditions").size());
    }

    @Test void unknownLibraryMethodNeverGuessesReadOrSql() throws Exception {
        var fixture = analyze("mapper.touch();", "", Map.of());
        JsonNode fact = node(tree(fixture), "dataop:demo.Mapper#touch()").path("dataOperation");
        assertEquals("unknown", fact.path("verb").asText()); assertEquals("unknown", fact.path("operation").asText());
        assertFalse(fact.path("conditionsComplete").asBoolean()); assertFalse(fact.has("sql")); valid(tree(fixture));
    }

    @Test void annotationSqlIsExactAndOnlyItsOriginalDiagnosticIsRemoved() throws Exception {
        String sql = "SELECT * FROM orders WHERE oid = #{id} AND deleted = 0";
        var fixture = analyze("mapper.find(1L);", "@org.apache.ibatis.annotations.Select(\"" + sql + "\") Entity find(Long id);", Map.of());
        JsonNode fact = fact(fixture, "find", "java.lang.Long");
        assertEquals(sql, fact.path("sql").asText()); assertEquals("annotation", fact.path("sqlSource").path("kind").asText());
        assertEquals("table:orders", fact.path("table").asText()); assertEquals(2, fact.path("conditions").size());
        assertTrue(fact.path("conditionsComplete").asBoolean());
        assertFalse(tree(fixture).path("diagnostics").toString().contains("SQL_NOT_ANALYZED"));
        JsonNode access = edges(tree(fixture), "accesses").get(0);
        assertEquals("java:demo.Mapper#find(java.lang.Long)", access.path("from").asText());
        assertEquals("read", access.path("operation").asText()); assertEquals("certain", access.path("certainty").asText());
        valid(tree(fixture));
    }

    @Test void localConstantSqlIsActualConcatenatedValue() throws Exception {
        var fixture = analyze("mapper.find(1L);", "String SQL=\"SELECT * FROM orders\"; @org.apache.ibatis.annotations.Select(SQL + \" WHERE oid = #{id}\") Entity find(Long id);", Map.of());
        assertEquals("SELECT * FROM orders WHERE oid = #{id}", fact(fixture, "find", "java.lang.Long").path("sql").asText());
    }

    @Test void dynamicSqlRetainsExactTextButNeverClaimsComplete() throws Exception {
        String sql = "<script>SELECT * FROM orders <where><if test='id != null'>oid = #{id}</if></where></script>";
        var fixture = analyze("mapper.find(1L);", "@org.apache.ibatis.annotations.Select(\"" + sql + "\") Entity find(Long id);", Map.of());
        JsonNode fact = fact(fixture, "find", "java.lang.Long"); assertEquals(sql, fact.path("sql").asText()); assertFalse(fact.path("conditionsComplete").asBoolean());
    }

    @Test void unresolvedSqlIsNotInventedAndOldUnknownEvidenceIsKept() throws Exception {
        var fixture = analyze("mapper.find(1L);", "@org.apache.ibatis.annotations.Select(missing) Entity find(Long id);", Map.of());
        JsonNode fact = fact(fixture, "find", "java.lang.Long");
        assertEquals("annotation-sql", fact.path("style").asText()); assertFalse(fact.has("sql")); assertFalse(fact.path("conditionsComplete").asBoolean());
        assertTrue(tree(fixture).path("diagnostics").toString().contains("SQL_NOT_ANALYZED"));
        assertEquals("unknown", edges(tree(fixture), "accesses").get(0).path("operation").asText());
    }

    @Test void xmlUsesOnlyMatchingNamespaceStatementAndExactSourceBody() throws Exception {
        var first = analyze("mapper.find(1L);", "Entity find(Long id);", Map.of());
        String sql = "\n  SELECT * FROM orders WHERE oid = #{id}\n ";
        Path xml = first.root().resolve("src/main/resources/mapper.xml"); Files.createDirectories(xml.getParent());
        Files.writeString(xml, "<mapper namespace=\"demo.Mapper\"><select id=\"find\">" + sql + "</select></mapper>");
        var fixture = analyzeRoot(first.root()); JsonNode fact = fact(fixture, "find", "java.lang.Long");
        assertEquals(sql, fact.path("sql").asText()); assertEquals("xml-sql", fact.path("style").asText());
        assertEquals("src/main/resources/mapper.xml", fact.path("sqlSource").path("evidence").path("file").asText()); valid(tree(fixture));
    }

    @Test void multipleStatementsDoNotFlattenBooleanOrOperationSemantics() throws Exception {
        var fixture = analyze("mapper.query();", "default Entity query(){selectById(1L);return selectOne(new LambdaQueryWrapper<Entity>().eq(Entity::getCustomerName,\"x\"));}", Map.of());
        JsonNode fact = fact(fixture, "query", ""); assertFalse(fact.path("conditionsComplete").asBoolean()); assertEquals(0, fact.path("conditions").size());
    }

    @Test void unresolvedOverloadAddsOnlyConservativeEndpointAndPreservesDiagnosticAndCandidates() throws Exception {
        var fixture = analyze("mapper.update(missing);", "", Map.of());
        JsonNode doc = tree(fixture), data = node(doc, "dataop:demo.Mapper#update(?)");
        assertFalse(data.path("dataOperation").path("conditionsComplete").asBoolean());
        assertEquals(1, fixture.metrics().unresolvedCalls());
        assertEquals(1, edges(doc, "calls").size());
        JsonNode access = edges(doc, "accesses").get(0);
        assertEquals("overload_independent", access.path("resolution").asText()); assertEquals(2, access.path("candidates").size());
        assertEquals("CALL_UNRESOLVED", doc.path("diagnostics").get(0).path("code").asText()); valid(doc);
    }

    @Test void emittedDeclarationWithoutHistoricalAccessGetsOnlyAnIncompleteFact() throws Exception {
        var fixture = analyze("mapper.query(\"x\");", "default Entity query(String name){return selectUnresolved(new LambdaQueryWrapper<Entity>().eq(Entity::getCustomerName,name));}", Map.of());
        JsonNode doc = tree(fixture), fact = fact(fixture, "query", "java.lang.String");
        assertEquals("declared-wrapper", fact.path("style").asText()); assertFalse(fact.path("conditionsComplete").asBoolean());
        assertEquals("customer_name", fact.path("conditions").get(0).path("column").asText());
        assertEquals(0, edges(doc, "accesses").size()); assertEquals(1, edges(doc, "calls").size());
        assertFalse(doc.path("nodes").toString().contains("dataop:")); valid(doc);
    }

    @ParameterizedTest @ValueSource(strings={"INSERT INTO orders (oid, customer_name) VALUES (#{id}, #{name})", "UPDATE orders SET customer_name = #{name} WHERE oid = #{id}", "DELETE FROM orders WHERE oid = #{id}"})
    void sqlWritesModelLiteralColumnsAndNeverClaimUnmodeledAssignmentsComplete(String sql) throws Exception {
        String annotation = sql.startsWith("INSERT") ? "Insert" : sql.startsWith("UPDATE") ? "Update" : "Delete";
        var fixture = analyze("mapper.change(1L);", "@org.apache.ibatis.annotations." + annotation + "(\"" + sql + "\") int change(Long id);", Map.of());
        JsonNode fact = fact(fixture, "change", "java.lang.Long");
        assertEquals(sql, fact.path("sql").asText()); assertEquals("write", fact.path("operation").asText());
        assertTrue(fact.path("conditionsComplete").asBoolean());
        if (!annotation.equals("Delete")) assertFalse(fact.path("set").isEmpty());
        valid(tree(fixture));
    }

    @Test void sqlOrderingLimitAndUnsupportedClausesAreConservative() throws Exception {
        String methods = "@org.apache.ibatis.annotations.Select(\"SELECT * FROM orders WHERE oid = #{id} ORDER BY oid DESC LIMIT 1\") Entity find(Long id);"
                + "@org.apache.ibatis.annotations.Update(\"UPDATE orders SET oid = oid + 1\") int change();";
        var fixture = analyze("mapper.find(1L); mapper.change();", methods, Map.of());
        JsonNode read = fact(fixture, "find", "java.lang.Long"), write = fact(fixture, "change", "");
        assertEquals("desc", read.path("orderBy").get(0).path("direction").asText()); assertEquals("1", read.path("limit").asText());
        assertTrue(read.path("conditionsComplete").asBoolean()); assertFalse(write.path("conditionsComplete").asBoolean());
    }

    @Test void commentedXmlStatementsAreNotSqlSources() throws Exception {
        var first = analyze("mapper.find(1L);", "Entity find(Long id);", Map.of());
        Path xml = first.root().resolve("src/main/resources/mapper.xml"); Files.createDirectories(xml.getParent());
        Files.writeString(xml, "<mapper namespace=\"demo.Mapper\"><!-- <select id=\"find\">SELECT * FROM fake</select> --></mapper>");
        JsonNode fact = fact(analyzeRoot(first.root()), "find", "java.lang.Long");
        assertFalse(fact.has("sql")); assertFalse(fact.path("conditionsComplete").asBoolean());
    }

    @Test void frozen09RejectsNewFactsWhileCurrentRejectsMalformedDataOperations() throws Exception {
        var fixture = analyze("mapper.insert(new Entity());", "", Map.of());
        ObjectNode doc = (ObjectNode) tree(fixture); valid(doc);
        var frozen = JsonSchemaFactory.getInstance(SpecVersion.VersionFlag.V202012).getSchema(JSON.readTree(Files.readAllBytes(Path.of("../contract/traqen-index-0.9.schema.json"))));
        ObjectNode old = doc.deepCopy(); old.put("schemaVersion", "0.9"); ((ObjectNode) old.path("analyzer")).put("version", "0.9.0");
        assertFalse(frozen.validate(old).isEmpty());
        ObjectNode inherited = (ObjectNode) node(doc, "dataop:demo.Mapper#insert(demo.Entity)");
        ((ObjectNode) inherited.path("dataOperation")).put("sql", "invented");
        var current = JsonSchemaFactory.getInstance(SpecVersion.VersionFlag.V202012).getSchema(JSON.readTree(Files.readAllBytes(Path.of("../contract/traqen-index.schema.json"))));
        assertFalse(current.validate(doc).isEmpty(), "sql requires explicit source evidence");
    }
}
