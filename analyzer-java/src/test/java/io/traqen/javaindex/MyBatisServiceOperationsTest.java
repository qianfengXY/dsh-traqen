package io.traqen.javaindex;
import com.fasterxml.jackson.databind.*;
import java.nio.file.*;
import java.util.*;
import org.junit.jupiter.api.Test;
import org.junit.jupiter.params.ParameterizedTest;
import org.junit.jupiter.params.provider.ValueSource;
import static org.junit.jupiter.api.Assertions.*;

/** All sources are tiny synthetic fixtures. No application build or dependency JAR. */
class MyBatisServiceOperationsTest {
    private Path directory() throws Exception {Path root=Path.of("target/tmp").toAbsolutePath();Files.createDirectories(root);return Files.createTempDirectory(root,"service-contract-");}
    private void put(Path root,String name,String text) throws Exception {Path path=root.resolve("src/main/java/"+name);Files.createDirectories(path.getParent());Files.writeString(path,text);}
    private JsonNode run(Path repo) throws Exception {return run(repo,true);}
    private JsonNode run(Path repo,boolean inference) throws Exception {Path out=directory().resolve("index.json");List<String> args=new ArrayList<>(List.of("index","--repo-root",repo.toString(),"--archive-commit","f".repeat(40),"--discover-roots","--all-methods","--no-config-values","--out",out.toString()));if(inference)args.add("--framework-inference");Main.run(args.toArray(String[]::new));return new ObjectMapper().readTree(Files.readAllBytes(out));}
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
    @ParameterizedTest
    @ValueSource(strings={"com.baomidou.mybatisplus.extension.service","com.baomidou.mybatisplus.spring.service"})
    void customSameNameAnnotationIsNotAFrameworkTable(String pkg) throws Exception {
        Path root=directory();
        put(root,"example/TableName.java","package example; @interface TableName {String value();}");
        put(root,"example/Entity.java","package example; @TableName(\"not_a_table\") class Entity {}");
        put(root,"example/Consumer.java","package example; class Consumer {"+pkg+".IService<Entity> service;void run(){service.list();}}");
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
    @ParameterizedTest
    @ValueSource(strings={"com.baomidou.mybatisplus.extension.service","com.baomidou.mybatisplus.spring.service"})
    void realInterfaceDeclarationWinsOverSourceOnlyContract(String pkg) throws Exception {
        Path root=directory();entity(root);
        put(root,pkg.replace('.','/')+"/IService.java","package "+pkg+"; public interface IService<T>{void customOnly();}");
        put(root,"example/Service.java","package example; class Service extends "+pkg+".impl.ServiceImpl<Mapper,Entity> {void run(){save(new Entity());}}");
        assertTrue(edges(run(root),"accesses").isEmpty());
    }

    private List<JsonNode> operationsCalledBy(JsonNode data,String caller) {
        Set<String> ids=new HashSet<>();
        for(JsonNode edge:edges(data,"calls")) if(caller.equals(edge.path("from").asText())) ids.add(edge.path("to").asText());
        List<JsonNode> result=new ArrayList<>();
        for(JsonNode node:data.path("nodes")) if("data_operation".equals(node.path("kind").asText())&&ids.contains(node.path("id").asText())) result.add(node);
        return result;
    }

    @ParameterizedTest
    @ValueSource(strings={"com.baomidou.mybatisplus.extension.service","com.baomidou.mybatisplus.spring.service"})
    void all48EffectiveDataOverloadsResolveForBothHistoricalPackages(String pkg) throws Exception {
        Path root=directory();entity(root);
        put(root,"example/Consumer.java","""
            package example;
            import java.util.*;
            import com.baomidou.mybatisplus.core.conditions.Wrapper;
            import com.baomidou.mybatisplus.core.metadata.IPage;
            class Consumer {
              %s.IService<Entity> service;
              Collection<Entity> entities; Collection<Long> ids; Entity entity; Map<String,Object> values;
              Wrapper<Entity> wrapper; IPage<Entity> page; IPage<Map<String,Object>> maps;
              java.util.function.Function<Object,String> convert;
              void reads(){
                service.getById(1L); service.getOptById(1L);
                service.getOne(wrapper); service.getOne(wrapper,false);
                service.getOneOpt(wrapper); service.getOneOpt(wrapper,false);
                service.getMap(wrapper); service.getObj(wrapper,convert);
                service.list(); service.list(wrapper); service.list(page); service.list(page,wrapper);
                service.listByIds(ids); service.listByMap(values);
                service.listMaps(); service.listMaps(wrapper); service.listMaps(maps); service.listMaps(maps,wrapper);
                service.listObjs(); service.listObjs(wrapper); service.listObjs(convert); service.listObjs(wrapper,convert);
                service.count(); service.count(wrapper); service.exists(wrapper);
                service.page(page); service.page(page,wrapper); service.pageMaps(maps); service.pageMaps(maps,wrapper);
              }
              void writes(){
                service.save(entity); service.saveBatch(entities); service.saveBatch(entities,2);
                service.saveOrUpdate(entity); service.saveOrUpdateBatch(entities); service.saveOrUpdateBatch(entities,2);
                service.removeById(1L); service.removeById(1L,true); service.removeById(entity);
                service.removeByIds(ids); service.removeByIds(ids,true); service.removeBatchByIds(ids);
                service.removeByMap(values); service.remove(wrapper);
                service.updateById(entity); service.updateBatchById(entities); service.updateBatchById(entities,2);
                service.update(wrapper); service.update(entity,wrapper);
              }
            }
            """.formatted(pkg));
        JsonNode data=run(root);
        List<JsonNode> reads=operationsCalledBy(data,"java:example.Consumer#reads()"),writes=operationsCalledBy(data,"java:example.Consumer#writes()");
        assertEquals(29,reads.size(),data.path("diagnostics").toString());
        assertEquals(19,writes.size(),data.path("diagnostics").toString());
        assertTrue(reads.stream().allMatch(n->"read".equals(n.path("dataOperation").path("operation").asText())));
        assertTrue(writes.stream().allMatch(n->"write".equals(n.path("dataOperation").path("operation").asText())));
        assertTrue(reads.stream().anyMatch(n->"exists".equals(n.path("dataOperation").path("verb").asText())));
        assertEquals(Set.of("table:items"),new HashSet<>(edges(data,"accesses").stream().map(e->e.path("to").asText()).toList()));
    }

    @ParameterizedTest
    @ValueSource(strings={"com.baomidou.mybatisplus.extension.service","com.baomidou.mybatisplus.spring.service"})
    void factoriesNeverAccessTablesButTheirTerminalsDo(String pkg) throws Exception {
        Path root=directory();entity(root);
        put(root,"example/Service.java","""
            package example;
            class Service extends %s.impl.ServiceImpl<Mapper,Entity> {
              void factoryOnly(){query();update();lambdaQuery();lambdaQuery(new Entity());lambdaUpdate();ktQuery();ktUpdate();getBaseMapper();getEntityClass();getMapperClass();}
              void terminal(){query().eq("id",1L).exists();update().update();lambdaQuery().oneOpt();lambdaUpdate().remove();}
            }
            """.formatted(pkg));
        JsonNode data=run(root);
        assertTrue(operationsCalledBy(data,"java:example.Service#factoryOnly()").isEmpty());
        List<JsonNode> terminal=operationsCalledBy(data,"java:example.Service#terminal()");
        assertEquals(4,terminal.size(),data.path("diagnostics").toString());
        assertEquals(2,terminal.stream().filter(n->"read".equals(n.path("dataOperation").path("operation").asText())).count());
        assertEquals(2,terminal.stream().filter(n->"write".equals(n.path("dataOperation").path("operation").asText())).count());
    }

    @Test void mixedNamespacesAndMultilevelGenericsKeepEntitiesSeparate() throws Exception {
        Path root=directory();entity(root);
        put(root,"example/Other.java","package example; @com.baomidou.mybatisplus.annotation.TableName(\"other_items\") class Other {}");
        put(root,"example/OtherMapper.java","package example; interface OtherMapper extends com.baomidou.mybatisplus.core.mapper.BaseMapper<Other> {}");
        put(root,"example/Service.java","""
            package example;
            abstract class Middle<M extends com.baomidou.mybatisplus.core.mapper.BaseMapper<X>,X> extends com.baomidou.mybatisplus.spring.service.impl.ServiceImpl<M,X> {}
            class Service extends Middle<Mapper,Entity> {
              com.baomidou.mybatisplus.extension.service.IService<Other> legacy;
              void run(){list();getBaseMapper().insert(new Entity());lambdaQuery().eq(e->e.id,1L).list();legacy.list();}
            }
            """);
        JsonNode data=run(root);
        assertEquals(Set.of("table:items","table:other_items"),new HashSet<>(edges(data,"accesses").stream().map(e->e.path("to").asText()).toList()));
        var calls=operationsCalledBy(data,"java:example.Service#run()");
        assertTrue(calls.stream().anyMatch(n->n.path("owner").asText().contains("IService<example.Other>")&&n.path("dataOperation").path("table").asText().equals("table:other_items")));
        assertTrue(calls.stream().filter(n->!n.path("owner").asText().contains("IService<example.Other>")).allMatch(n->n.path("dataOperation").path("table").asText().equals("table:items")));
    }

    @ParameterizedTest
    @ValueSource(strings={"com.baomidou.mybatisplus.extension.service","com.baomidou.mybatisplus.spring.service"})
    void realRepositoryParentsAreRecognizedByDeclarationAndEntityPosition(String pkg) throws Exception {
        Path root=directory();entity(root);
        String repository="com.baomidou.mybatisplus.extension.repository";
        String crud=pkg.contains(".spring.")?"com.baomidou.mybatisplus.spring.repository":repository;
        put(root,repository.replace('.','/')+"/IRepository.java","""
            package com.baomidou.mybatisplus.extension.repository;
            public interface IRepository<T> {
              default java.util.List<T> list(){return null;}
              default boolean exists(com.baomidou.mybatisplus.core.conditions.Wrapper<T> wrapper){return false;}
            }
            """);
        put(root,repository.replace('.','/')+"/AbstractRepository.java","""
            package com.baomidou.mybatisplus.extension.repository;
            public abstract class AbstractRepository<M extends com.baomidou.mybatisplus.core.mapper.BaseMapper<T>,T> implements IRepository<T> {
              public T getOne(com.baomidou.mybatisplus.core.conditions.Wrapper<T> wrapper,boolean throwEx){return null;}
              public boolean saveOrUpdate(T entity){return false;}
              public boolean removeById(java.io.Serializable id,boolean useFill){return false;}
            }
            """);
        put(root,crud.replace('.','/')+"/CrudRepository.java","""
            package %s;
            public abstract class CrudRepository<M extends com.baomidou.mybatisplus.core.mapper.BaseMapper<T>,T>
                extends com.baomidou.mybatisplus.extension.repository.AbstractRepository<M,T> {
              protected M baseMapper;
              public M getBaseMapper(){return baseMapper;}
              public boolean saveBatch(java.util.Collection<T> entities,int size){return false;}
            }
            """.formatted(crud));
        put(root,pkg.replace('.','/')+"/IService.java","""
            package %s;
            public interface IService<T> extends com.baomidou.mybatisplus.extension.repository.IRepository<T> {
              default boolean saveBatch(java.util.Collection<T> entities){return false;}
            }
            """.formatted(pkg));
        put(root,pkg.replace('.','/')+"/impl/ServiceImpl.java","""
            package %s.impl;
            public class ServiceImpl<M extends com.baomidou.mybatisplus.core.mapper.BaseMapper<T>,T>
                extends %s.CrudRepository<M,T> implements %s.IService<T> {}
            """.formatted(pkg,crud,pkg));
        put(root,"example/Service.java","""
            package example;
            abstract class Middle<M extends com.baomidou.mybatisplus.core.mapper.BaseMapper<X>,X> extends %s.impl.ServiceImpl<M,X> {}
            class Service extends Middle<Mapper,Entity> {
              java.util.Collection<Entity> entities;
              void run(){list();exists(null);getOne(null,false);saveOrUpdate(new Entity());removeById(1L,true);saveBatch(entities,2);saveBatch(entities);getBaseMapper().insert(new Entity());}
            }
            """.formatted(pkg));
        JsonNode data=run(root);
        Set<String> providers=new HashSet<>(operationsCalledBy(data,"java:example.Service#run()").stream().map(n->n.path("provider").asText()).toList());
        assertTrue(providers.containsAll(Set.of(repository+".IRepository",repository+".AbstractRepository",crud+".CrudRepository",pkg+".IService")),data.path("diagnostics").toString());
        assertEquals(Set.of("table:items"),new HashSet<>(edges(data,"accesses").stream().map(e->e.path("to").asText()).toList()));
    }

    @ParameterizedTest
    @ValueSource(strings={"com.baomidou.mybatisplus.extension.service","com.baomidou.mybatisplus.spring.service"})
    void realChainParentDeclarationsStillRecognizeOnlyTerminals(String pkg) throws Exception {
        Path root=directory();entity(root);
        put(root,"com/baomidou/mybatisplus/extension/conditions/query/ChainQuery.java","""
            package com.baomidou.mybatisplus.extension.conditions.query;
            public interface ChainQuery<T> {default java.util.List<T> list(){return null;} default boolean exists(){return false;}}
            """);
        put(root,"com/baomidou/mybatisplus/extension/conditions/query/LambdaQueryChainWrapper.java","""
            package com.baomidou.mybatisplus.extension.conditions.query;
            public class LambdaQueryChainWrapper<T> implements ChainQuery<T> {}
            """);
        put(root,"com/baomidou/mybatisplus/extension/conditions/update/ChainUpdate.java","""
            package com.baomidou.mybatisplus.extension.conditions.update;
            public interface ChainUpdate<T> {default boolean update(){return false;} default boolean remove(){return false;}}
            """);
        put(root,"com/baomidou/mybatisplus/extension/conditions/update/LambdaUpdateChainWrapper.java","""
            package com.baomidou.mybatisplus.extension.conditions.update;
            public class LambdaUpdateChainWrapper<T> implements ChainUpdate<T> {}
            """);
        put(root,"example/Service.java","""
            package example;
            class Service extends %s.impl.ServiceImpl<Mapper,Entity> {
              void factories(){lambdaQuery();lambdaUpdate();update();}
              void run(){lambdaQuery().list();lambdaQuery().exists();lambdaUpdate().update();lambdaUpdate().remove();}
            }
            """.formatted(pkg));
        JsonNode data=run(root);
        assertTrue(operationsCalledBy(data,"java:example.Service#factories()").isEmpty());
        List<JsonNode> calls=operationsCalledBy(data,"java:example.Service#run()");
        assertEquals(4,calls.size(),data.path("diagnostics").toString());
        assertEquals(Set.of(MyBatisServiceContract.CHAIN_QUERY,MyBatisServiceContract.CHAIN_UPDATE),new HashSet<>(calls.stream().map(n->n.path("provider").asText()).toList()));
    }

    @ParameterizedTest
    @ValueSource(strings={"com.baomidou.mybatisplus.extension.service","com.baomidou.mybatisplus.spring.service"})
    void missingOrConflictingEntityTablesRemainUnproven(String pkg) throws Exception {
        Path root=directory();entity(root);
        put(root,"example/Other.java","package example; @com.baomidou.mybatisplus.annotation.TableName(\"other_items\") class Other {}");
        put(root,"example/Unknown.java","package example; class Unknown {}");
        String opposite=pkg.contains(".spring.")?"com.baomidou.mybatisplus.extension.service":"com.baomidou.mybatisplus.spring.service";
        put(root,"example/Negative.java","""
            package example;
            class Missing { %s.IService<Unknown> service; void run(){service.list();} }
            abstract class Conflicting extends %s.impl.ServiceImpl<Mapper,Entity> implements %s.IService<Other> {void run(){list();}}
            """.formatted(pkg,pkg,opposite));
        JsonNode data=run(root);
        assertTrue(edges(data,"accesses").isEmpty());
        assertTrue(data.path("diagnostics").toString().contains("SERVICE_ENTITY_OR_TABLE_UNRESOLVED"));
    }

    @ParameterizedTest
    @ValueSource(strings={"com.baomidou.mybatisplus.extension.service","com.baomidou.mybatisplus.spring.service"})
    void exactProjectPageOverloadIsNotHiddenByInheritedFrameworkGenericPage(String pkg) throws Exception {
        Path root=pageOverloadFixture(pkg);
        JsonNode expanded=run(root);
        String proof=pageOverloadResolutionEvidence(root);
        // Control A: without the inherited page overload, missing entity ancestry is not needed.
        Path noPage=pageOverloadFixture(pkg);
        put(noPage,pkg.replace('.','/')+"/IService.java","package "+pkg+"; public interface IService<T>{}");
        JsonNode withoutInheritedPage=run(noPage);
        // Control B: keep the complete service API and add only the official AR hierarchy shape.
        Path complete=pageOverloadFixture(pkg);
        put(complete,"com/baomidou/mybatisplus/extension/activerecord/AbstractModel.java","package com.baomidou.mybatisplus.extension.activerecord; public abstract class AbstractModel<T extends AbstractModel<?>> implements java.io.Serializable {}");
        String modelPackage=pkg.replace(".service",".activerecord");
        put(complete,modelPackage.replace('.','/')+"/Model.java","package "+modelPackage+"; public abstract class Model<T extends Model<?>> extends com.baomidou.mybatisplus.extension.activerecord.AbstractModel<T> {}");
        JsonNode withOfficialModelShape=run(complete);
        String caller="java:example.Consumer#page(com.baomidou.mybatisplus.extension.plugins.pagination.Page,example.Entity)";
        String target="java:example.ProjectService#page(com.baomidou.mybatisplus.extension.plugins.pagination.Page,example.Entity)";
        assertTrue(edges(withoutInheritedPage,"calls").stream().anyMatch(e->caller.equals(e.path("from").asText())&&target.equals(e.path("to").asText())&&"certain".equals(e.path("certainty").asText())),withoutInheritedPage.path("diagnostics").toString());
        assertTrue(edges(withOfficialModelShape,"calls").stream().anyMatch(e->caller.equals(e.path("from").asText())&&target.equals(e.path("to").asText())&&"certain".equals(e.path("certainty").asText())),withOfficialModelShape.path("diagnostics").toString());
        assertTrue(operationsCalledBy(withOfficialModelShape,caller).isEmpty(),"The exact project overload is not a framework data operation");
        assertTrue(edges(expanded,"calls").stream().anyMatch(e->caller.equals(e.path("from").asText())&&target.equals(e.path("to").asText())&&"certain".equals(e.path("certainty").asText())),proof+"\n"+expanded.path("diagnostics"));
        assertTrue(operationsCalledBy(expanded,caller).isEmpty(),"A project-defined overload must not become a framework data operation");
    }

    private Path pageOverloadFixture(String pkg) throws Exception {
        Path root=directory();entity(root);
        put(root,"example/Entity.java","package example; @com.baomidou.mybatisplus.annotation.TableName(\"items\") public class Entity extends "+pkg.replace(".service",".activerecord")+".Model<Entity> {}");
        put(root,"example/ProjectService.java","""
            package example;
            import com.baomidou.mybatisplus.extension.plugins.pagination.Page;
            public interface ProjectService extends %s.IService<Entity> {
              Object page(Page page,Entity entity);
            }
            """.formatted(pkg));
        put(root,"example/Consumer.java","""
            package example;
            import com.baomidou.mybatisplus.extension.plugins.pagination.Page;
            class Consumer {
              ProjectService service;
              Object page(Page page,Entity entity){return service.page(page,entity);}
            }
            """);
        return root;
    }

    @ParameterizedTest
    @ValueSource(strings={"com.baomidou.mybatisplus.extension.service","com.baomidou.mybatisplus.spring.service"})
    void unrelatedMissingActiveRecordParentIsNotInvented(String pkg) throws Exception {
        Path root=pageOverloadFixture(pkg);
        put(root,"example/Entity.java","package example; public class Entity extends MissingModel<Entity> {}");
        JsonNode data=run(root);
        assertTrue(edges(data,"calls").stream().noneMatch(e->e.path("from").asText().startsWith("java:example.Consumer#page(")));
        assertTrue(data.path("diagnostics").findValuesAsText("expression").contains("service.page(page,entity)"));
    }

    @ParameterizedTest
    @ValueSource(strings={"com.baomidou.mybatisplus.extension.service","com.baomidou.mybatisplus.spring.service"})
    void realActiveRecordDeclarationWinsOverShapeOnlyModel(String pkg) throws Exception {
        Path root=pageOverloadFixture(pkg);
        String modelPackage=pkg.replace(".service",".activerecord");
        put(root,modelPackage.replace('.','/')+"/Model.java","package "+modelPackage+"; public abstract class Model<T extends Model<?>> extends MissingRealParent {}");
        JsonNode data=run(root);
        assertTrue(edges(data,"calls").stream().noneMatch(e->e.path("from").asText().startsWith("java:example.Consumer#page(")));
        assertTrue(data.path("diagnostics").findValuesAsText("expression").contains("service.page(page,entity)"));
    }

    @ParameterizedTest
    @ValueSource(strings={"com.baomidou.mybatisplus.extension.service","com.baomidou.mybatisplus.spring.service"})
    void activeRecordShapeDoesNotInventCrudOrSqlMethods(String pkg) throws Exception {
        Path root=pageOverloadFixture(pkg);
        put(root,"example/ActiveRecordConsumer.java","package example; class ActiveRecordConsumer {Entity entity;void run(){entity.insert();entity.updateById();entity.sql();}}");
        JsonNode data=run(root);
        assertTrue(edges(data,"accesses").isEmpty());
        assertTrue(edges(data,"calls").stream().noneMatch(e->e.path("from").asText().equals("java:example.ActiveRecordConsumer#run()")));
        for(String expression:List.of("entity.insert()","entity.updateById()","entity.sql()"))assertTrue(data.path("diagnostics").findValuesAsText("expression").contains(expression),data.path("diagnostics").toString());
    }

    private String pageOverloadResolutionEvidence(Path root) throws Exception {
        var solver=new com.github.javaparser.symbolsolver.resolution.typesolvers.CombinedTypeSolver(new com.github.javaparser.symbolsolver.resolution.typesolvers.ReflectionTypeSolver(true));
        var config=new com.github.javaparser.ParserConfiguration().setSymbolResolver(new com.github.javaparser.symbolsolver.JavaSymbolSolver(solver));
        solver.add(new com.github.javaparser.symbolsolver.resolution.typesolvers.JavaParserTypeSolver(root.resolve("src/main/java"),config));
        FrameworkInference.install(solver);
        var unit=new com.github.javaparser.JavaParser(config).parse(root.resolve("src/main/java/example/Consumer.java")).getResult().orElseThrow();
        var call=unit.findFirst(com.github.javaparser.ast.expr.MethodCallExpr.class).orElseThrow();
        StringBuilder proof=new StringBuilder("receiver=").append(call.getScope().orElseThrow().calculateResolvedType().describe());
        List<com.github.javaparser.resolution.types.ResolvedType> arguments=new ArrayList<>();
        for(var argument:call.getArguments())arguments.add(argument.calculateResolvedType());
        proof.append(" actual=").append(arguments.stream().map(t->t.describe()).toList());
        try {proof.append(" original=").append(call.resolve().getQualifiedSignature());}
        catch(RuntimeException failure){proof.append(" originalFailure=").append(failure.getClass().getName()).append(": ").append(failure.getMessage()).append(" stack=").append(Arrays.stream(failure.getStackTrace()).limit(8).map(StackTraceElement::toString).toList());}
        try {proof.append(" usage=").append(com.github.javaparser.symbolsolver.javaparsermodel.JavaParserFactory.getContext(call,solver).solveMethodAsUsage(call.getNameAsString(),new ArrayList<>(arguments)).map(u->u.getDeclaration().getQualifiedSignature()));}
        catch(RuntimeException failure){proof.append(" usageFailure=").append(failure.getClass().getName()).append(": ").append(failure.getMessage());}
        return proof.toString();
    }

    @Test void primitiveBoxingRetriesAreGenericAndKeepOverloadSafety() throws Exception {
        Path root=directory();
        put(root,"example/BoxApi.java","""
            package example;
            class BoxApi {
              void serializable(java.io.Serializable value){}
              void number(Number value){}
              void object(Object value){}
              void precise(long value){}
              void precise(Long value){}
              void widening(long value){}
              void widening(Number value){}
              <U> U identity(U value){return value;}
              void wrong(Integer value){}
              void ambiguous(java.io.Serializable value){}
              void ambiguous(Comparable<?> value){}
              void concreteAmbiguous(java.io.Serializable value){}
              void concreteAmbiguous(Comparable<Long> value){}
              void nullable(String value){}
              void nullable(Integer value){}
              void mixedNull(java.io.Serializable value,String other){}
              void mixedNull(java.io.Serializable value,Integer other){}
            }
            class Child extends BoxApi { @Override void serializable(java.io.Serializable value){} }
            """);
        put(root,"example/Consumer.java","""
            package example;
            class Consumer {
              BoxApi api; Child child;
              void valid(){api.serializable(1L);api.number(1);api.object(true);api.precise(1L);api.widening(1);api.identity(1L);}
              void override(){child.serializable(1L);}
              void invalid(){api.wrong(1L);api.ambiguous(1L);api.concreteAmbiguous(1L);api.nullable(null);api.mixedNull(1L,null);api.serializable(unknown);}
            }
            """);
        JsonNode data=run(root,false); // JDK conversion is independent of framework inference.
        Set<String> targets=new HashSet<>(edges(data,"calls").stream().filter(e->e.path("from").asText().equals("java:example.Consumer#valid()")&&e.path("certainty").asText().equals("certain")).map(e->e.path("to").asText()).toList());
        assertTrue(targets.containsAll(Set.of("java:example.BoxApi#serializable(java.io.Serializable)","java:example.BoxApi#number(java.lang.Number)","java:example.BoxApi#object(java.lang.Object)","java:example.BoxApi#precise(long)","java:example.BoxApi#widening(long)","java:example.BoxApi#identity(java.lang.Object)")),targets.toString());
        assertFalse(targets.contains("java:example.BoxApi#precise(java.lang.Long)"));
        assertFalse(targets.contains("java:example.BoxApi#widening(java.lang.Number)"));
        assertTrue(edges(data,"calls").stream().anyMatch(e->e.path("from").asText().equals("java:example.Consumer#override()")&&e.path("to").asText().equals("java:example.Child#serializable(java.io.Serializable)")&&e.path("certainty").asText().equals("certain")));
        assertTrue(edges(data,"calls").stream().noneMatch(e->e.path("from").asText().equals("java:example.Consumer#invalid()")));
        for(String expression:List.of("api.wrong(1L)","api.ambiguous(1L)","api.concreteAmbiguous(1L)","api.nullable(null)","api.mixedNull(1L,null)","api.serializable(unknown)")) assertTrue(data.path("diagnostics").findValuesAsText("expression").contains(expression),data.path("diagnostics").toString());
        assertTrue(edges(data,"accesses").isEmpty()); // This entire fixture is unrelated to MyBatis.
    }

    @Test void concreteGenericReceiverBindingsRejectFalseResolvedPrimitiveTargets() throws Exception {
        Path root=directory();
        put(root,"example/Bound.java","""
            package example;
            class Entity {}
            class Bound<T> {
              void remove(T value){}
              void remove(java.io.Serializable value){}
              void genericOnly(T value){}
            }
            class Inherited extends Bound<Entity> {}
            """);
        put(root,"example/Consumer.java","""
            package example;
            class Consumer {
              Bound<Entity> bound; Inherited inherited;
              void valid(){bound.remove(1L);bound.remove(new Entity());inherited.remove(1L);}
              void invalid(){bound.genericOnly(1L);}
            }
            """);
        JsonNode data=run(root,false); // JDK conversion is independent of framework inference.
        Set<String> targets=new HashSet<>(edges(data,"calls").stream().filter(e->e.path("from").asText().equals("java:example.Consumer#valid()")&&e.path("certainty").asText().equals("certain")).map(e->e.path("to").asText()).toList());
        assertEquals(Set.of("java:example.Bound#remove(java.io.Serializable)","java:example.Bound#remove(java.lang.Object)"),targets);
        assertTrue(data.path("diagnostics").findValuesAsText("sourceMethod").stream().noneMatch("java:example.Consumer#valid()"::equals));
        assertTrue(edges(data,"calls").stream().noneMatch(e->e.path("from").asText().equals("java:example.Consumer#invalid()")));
        assertTrue(data.path("diagnostics").findValuesAsText("expression").contains("bound.genericOnly(1L)"));
        assertTrue(edges(data,"accesses").isEmpty());
    }

    @ParameterizedTest
    @ValueSource(strings={"com.baomidou.mybatisplus.extension.service","com.baomidou.mybatisplus.spring.service"})
    void overridesRawTypesAndCustomSameNamesNeverInventTables(String pkg) throws Exception {
        Path root=directory();entity(root);
        put(root,"example/Negative.java","""
            package example;
            interface IService<T> { java.util.List<T> list(); boolean save(T entity); }
            class ServiceImpl<T> {boolean save(T entity){return false;}}
            class Plain extends ServiceImpl<Entity> {IService<Entity> custom; void run(){save(new Entity());custom.list();}}
            class Raw extends %s.impl.ServiceImpl {void run(){list();}}
            class Override extends %s.impl.ServiceImpl<Mapper,Entity> {public boolean save(Entity entity){return true;}void run(){save(new Entity());}}
            """.formatted(pkg,pkg));
        JsonNode data=run(root);
        assertTrue(edges(data,"accesses").isEmpty());
        assertTrue(data.path("diagnostics").toString().contains("SERVICE_ENTITY_OR_TABLE_UNRESOLVED"));
    }
}
