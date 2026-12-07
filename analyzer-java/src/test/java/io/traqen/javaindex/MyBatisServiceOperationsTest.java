package io.traqen.javaindex;
import com.fasterxml.jackson.databind.*;
import java.nio.file.*;
import java.util.*;
import org.junit.jupiter.api.Test;
import static org.junit.jupiter.api.Assertions.*;

/** All sources are tiny synthetic fixtures. No application build or dependency JAR. */
class MyBatisServiceOperationsTest {
    private Path directory() throws Exception {Path root=Path.of("target/tmp").toAbsolutePath();Files.createDirectories(root);return Files.createTempDirectory(root,"service-contract-");}
    private void put(Path root,String name,String text) throws Exception {Path path=root.resolve("src/main/java/"+name);Files.createDirectories(path.getParent());Files.writeString(path,text);}
    private JsonNode run(Path repo) throws Exception {Path out=directory().resolve("index.json");Main.run(new String[]{"index","--repo-root",repo.toString(),"--archive-commit","f".repeat(40),"--discover-roots","--all-methods","--no-config-values","--framework-inference","--out",out.toString()});return new ObjectMapper().readTree(Files.readAllBytes(out));}
    private void entity(Path root) throws Exception {put(root,"example/Entity.java","package example; @com.baomidou.mybatisplus.annotation.TableName(\"items\") public class Entity { public Long id; }");put(root,"example/Mapper.java","package example; public interface Mapper extends com.baomidou.mybatisplus.core.mapper.BaseMapper<Entity> {}");}
    private List<JsonNode> edges(JsonNode data,String kind) {List<JsonNode> out=new ArrayList<>();for(var e:data.path("edges"))if(kind.equals(e.path("kind").asText()))out.add(e);return out;}
    @Test void inheritedCallsPrivateMembersAndMapperFieldRemainResolved() throws Exception {
        Path root=directory();entity(root);
        put(root,"example/Service.java","""
            package example;
            class Service extends com.baomidou.mybatisplus.extension.service.impl.ServiceImpl<Mapper,Entity> {
              Mapper injected;
              void run(){ local(); injected.insert(new Entity()); baseMapper.insert(new Entity()); getBaseMapper().updateById(new Entity()); save(new Entity()); list(); getOne(null); updateById(new Entity()); removeById(1L); }
              private void local(){}
              void factoryOnly(){lambdaQuery();lambdaUpdate();}
              void terminal(){lambdaQuery().list();lambdaUpdate().update();}
            }
            """);
        JsonNode data=run(root);
        assertTrue(edges(data,"calls").stream().anyMatch(e->e.path("from").asText().equals("java:example.Service#run()")&&e.path("to").asText().equals("java:example.Service#local()")&&e.path("certainty").asText().equals("certain")));
        assertTrue(edges(data,"calls").stream().anyMatch(e->e.path("from").asText().equals("java:example.Service#run()")&&e.path("to").asText().contains("Mapper#insert(")));
        assertTrue(edges(data,"accesses").stream().anyMatch(e->e.path("operation").asText().equals("read")&&e.path("to").asText().equals("table:items")));
        assertTrue(edges(data,"accesses").stream().anyMatch(e->e.path("operation").asText().equals("write")&&e.path("to").asText().equals("table:items")));
        assertTrue(edges(data,"calls").stream().noneMatch(e->e.path("from").asText().equals("java:example.Service#factoryOnly()")&&e.path("to").asText().startsWith("dataop:")));
        assertEquals(2,edges(data,"calls").stream().filter(e->e.path("from").asText().equals("java:example.Service#terminal()")&&e.path("to").asText().startsWith("dataop:")).count());
    }
    @Test void genericInterfaceReceiversDoNotConflateEntities() throws Exception {
        Path root=directory();entity(root);
        put(root,"example/Other.java","package example; @com.baomidou.mybatisplus.annotation.TableName(\"other_items\") class Other {}");
        put(root,"example/Consumer.java","""
            package example;
            class Consumer {
              com.baomidou.mybatisplus.extension.service.IService<Entity> first;
              com.baomidou.mybatisplus.extension.service.IService<Other> second;
              void run(){first.list();second.list();first.save(new Entity());}
            }
            """);
        JsonNode data=run(root);
        assertEquals(Set.of("table:items","table:other_items"),new HashSet<>(edges(data,"accesses").stream().map(e->e.path("to").asText()).toList()));
        assertEquals(2,edges(data,"accesses").stream().filter(e->e.path("operation").asText().equals("read")).map(e->e.path("from").asText()).distinct().count());
    }
    @Test void rawGenericAndSameNamedNonFrameworkMethodsNeverInventTables() throws Exception {
        Path root=directory();entity(root);
        put(root,"example/Raw.java","package example; class Raw extends com.baomidou.mybatisplus.extension.service.impl.ServiceImpl {void run(){list();}} class Plain {void save(Entity e){} void run(){save(new Entity());}}");
        JsonNode data=run(root);assertTrue(edges(data,"accesses").isEmpty());
        assertTrue(data.path("diagnostics").toString().contains("SERVICE_ENTITY_OR_TABLE_UNRESOLVED"));
    }
    @Test void projectOverrideIsNotRelabeledFrameworkDataAccess() throws Exception {
        Path root=directory();entity(root);
        put(root,"example/Service.java","package example; class Service extends com.baomidou.mybatisplus.extension.service.impl.ServiceImpl<Mapper,Entity> {public boolean save(Entity e){return true;}void run(){save(new Entity());}}");
        assertTrue(edges(run(root),"accesses").isEmpty());
    }
    @Test void unresolvedUnrelatedParentCannotPoisonPrivateMethodsOrOwnInjectedFields() throws Exception {
        Path root=directory();entity(root);
        put(root,"example/Broken.java","package example; class Broken extends MissingParent {Mapper mapper; void run(){local(\"ok\");mapper.insert(new Entity());} private void local(String value){} }");
        JsonNode data=run(root);
        assertTrue(edges(data,"calls").stream().anyMatch(e->e.path("from").asText().equals("java:example.Broken#run()")&&e.path("to").asText().equals("java:example.Broken#local(java.lang.String)")&&e.path("certainty").asText().equals("certain")));
        assertTrue(edges(data,"accesses").stream().anyMatch(e->e.path("to").asText().equals("table:items")));
    }
    @Test void customSameNameAnnotationIsNotAFrameworkTable() throws Exception {
        Path root=directory();
        put(root,"example/TableName.java","package example; @interface TableName {String value();}");
        put(root,"example/Entity.java","package example; @TableName(\"not_a_table\") class Entity {}");
        put(root,"example/Consumer.java","package example; class Consumer {com.baomidou.mybatisplus.extension.service.IService<Entity> service;void run(){service.list();}}");
        assertTrue(edges(run(root),"accesses").isEmpty());
    }
    @Test void multiLevelGenericServiceAndWrapperTerminalRemainBoundToSourceEntity() throws Exception {
        Path root=directory();entity(root);
        put(root,"example/Service.java","""
            package example;
            abstract class Middle<M extends com.baomidou.mybatisplus.core.mapper.BaseMapper<X>,X> extends com.baomidou.mybatisplus.extension.service.impl.ServiceImpl<M,X> {}
            class Service extends Middle<Mapper,Entity> {void run(){getBaseMapper().insert(new Entity());lambdaQuery().eq(e -> e.id,1L).list();}}
            """);
        JsonNode data=run(root);
        assertTrue(edges(data,"accesses").stream().anyMatch(e->e.path("operation").asText().equals("read")&&e.path("to").asText().equals("table:items")));
        assertTrue(edges(data,"accesses").stream().anyMatch(e->e.path("operation").asText().equals("write")&&e.path("to").asText().equals("table:items")));
    }
    @Test void realInterfaceDeclarationWinsOverSourceOnlyContract() throws Exception {
        Path root=directory();entity(root);
        put(root,"com/baomidou/mybatisplus/extension/service/IService.java","package com.baomidou.mybatisplus.extension.service; public interface IService<T>{void customOnly();}");
        put(root,"example/Service.java","package example; class Service extends com.baomidou.mybatisplus.extension.service.impl.ServiceImpl<Mapper,Entity> {void run(){save(new Entity());}}");
        assertTrue(edges(run(root),"accesses").isEmpty());
    }
}
