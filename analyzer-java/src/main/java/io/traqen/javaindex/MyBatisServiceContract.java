package io.traqen.javaindex;

import com.github.javaparser.resolution.declarations.ResolvedMethodDeclaration;
import java.util.*;

/**
 * Effective MyBatis-Plus service API at the 3.5.16 -> 3.5.17 package migration.
 * The two IService models deliberately share one flattened API, not a fictitious
 * inheritance relationship between the historical namespaces. Real declarations
 * still win in FrameworkInference; their repository/chain declaring types are
 * recognized here as well. See results/T87/mybatis-plus-contract.md for sources.
 */
final class MyBatisServiceContract {
    static final List<String> SERVICE_PACKAGES = List.of(
            "com.baomidou.mybatisplus.extension.service",
            "com.baomidou.mybatisplus.spring.service");
    static final String REPOSITORY = "com.baomidou.mybatisplus.extension.repository.IRepository";
    static final String ABSTRACT_REPOSITORY = "com.baomidou.mybatisplus.extension.repository.AbstractRepository";
    static final String LEGACY_CRUD = "com.baomidou.mybatisplus.extension.repository.CrudRepository";
    static final String SPRING_CRUD = "com.baomidou.mybatisplus.spring.repository.CrudRepository";
    static final String LAMBDA_QUERY = "com.baomidou.mybatisplus.extension.conditions.query.LambdaQueryChainWrapper";
    static final String LAMBDA_UPDATE = "com.baomidou.mybatisplus.extension.conditions.update.LambdaUpdateChainWrapper";
    static final String QUERY = "com.baomidou.mybatisplus.extension.conditions.query.QueryChainWrapper";
    static final String UPDATE = "com.baomidou.mybatisplus.extension.conditions.update.UpdateChainWrapper";
    static final String CHAIN_QUERY = "com.baomidou.mybatisplus.extension.conditions.query.ChainQuery";
    static final String CHAIN_UPDATE = "com.baomidou.mybatisplus.extension.conditions.update.ChainUpdate";
    static final String KT_QUERY = "com.baomidou.mybatisplus.extension.kotlin.KtQueryChainWrapper";
    static final String KT_UPDATE = "com.baomidou.mybatisplus.extension.kotlin.KtUpdateChainWrapper";
    private static final Map<String,Integer> SERVICE_ENTITIES;
    private static final Set<String> QUERY_PROVIDERS = Set.of(LAMBDA_QUERY, QUERY, CHAIN_QUERY, KT_QUERY);
    private static final Set<String> UPDATE_PROVIDERS = Set.of(LAMBDA_UPDATE, UPDATE, CHAIN_UPDATE, KT_UPDATE);
    private static final Map<String,Set<Integer>> READ = Map.ofEntries(
            Map.entry("getById", Set.of(1)), Map.entry("getOptById", Set.of(1)),
            Map.entry("getOne", Set.of(1,2)), Map.entry("getOneOpt", Set.of(1,2)),
            Map.entry("getMap", Set.of(1)), Map.entry("getObj", Set.of(2)),
            Map.entry("list", Set.of(0,1,2)), Map.entry("listByIds", Set.of(1)),
            Map.entry("listByMap", Set.of(1)), Map.entry("listMaps", Set.of(0,1,2)),
            Map.entry("listObjs", Set.of(0,1,2)), Map.entry("page", Set.of(1,2)),
            Map.entry("pageMaps", Set.of(1,2)), Map.entry("count", Set.of(0,1)),
            Map.entry("exists", Set.of(1)));
    private static final Map<String,Set<Integer>> WRITE = Map.ofEntries(
            Map.entry("save", Set.of(1)), Map.entry("saveBatch", Set.of(1,2)),
            Map.entry("saveOrUpdate", Set.of(1)), Map.entry("saveOrUpdateBatch", Set.of(1,2)),
            Map.entry("removeById", Set.of(1,2)), Map.entry("removeByIds", Set.of(1,2)),
            Map.entry("removeByMap", Set.of(1)), Map.entry("remove", Set.of(1)),
            Map.entry("removeBatchByIds", Set.of(1)), Map.entry("updateById", Set.of(1)),
            Map.entry("updateBatchById", Set.of(1,2)), Map.entry("update", Set.of(1,2)));
    private static final Map<String,Set<Integer>> QUERY_TERMINALS = Map.of(
            "list", Set.of(0,1), "one", Set.of(0), "oneOpt", Set.of(0),
            "count", Set.of(0), "exists", Set.of(0), "page", Set.of(1));
    private static final Map<String,Set<Integer>> UPDATE_TERMINALS = Map.of(
            "update", Set.of(0,1), "remove", Set.of(0));

    static {
        Map<String,Integer> values = new LinkedHashMap<>();
        for (String pkg : SERVICE_PACKAGES) {
            values.put(pkg + ".IService", 0);
            values.put(pkg + ".impl.ServiceImpl", 1);
        }
        values.put(REPOSITORY, 0);
        values.put(ABSTRACT_REPOSITORY, 1);
        values.put(LEGACY_CRUD, 1);
        values.put(SPRING_CRUD, 1);
        SERVICE_ENTITIES = Map.copyOf(values);
    }

    private MyBatisServiceContract() { }
    record Operation(String operation, String verb) { }

    static int entityParameter(String qualifiedName) {
        Integer position = SERVICE_ENTITIES.get(qualifiedName);
        if (position != null) return position;
        return QUERY_PROVIDERS.contains(qualifiedName) || UPDATE_PROVIDERS.contains(qualifiedName) ? 0 : -1;
    }

    static boolean provider(String qualifiedName) { return entityParameter(qualifiedName) >= 0; }

    /** Exact declaring FQN and effective method arity, never a receiver's simple name. */
    static Optional<Operation> operation(ResolvedMethodDeclaration declaration) {
        String name = declaration.getName();
        if (!READ.containsKey(name) && !WRITE.containsKey(name)
                && !QUERY_TERMINALS.containsKey(name) && !UPDATE_TERMINALS.containsKey(name)) return Optional.empty();
        String owner = declaration.declaringType().getQualifiedName();
        int arity = declaration.getNumberOfParams();
        boolean read;
        if (SERVICE_ENTITIES.containsKey(owner)) {
            if (accepts(READ, name, arity)) read = true;
            else if (accepts(WRITE, name, arity)) read = false;
            else return Optional.empty(); // In particular, service update() is a builder.
        } else if (QUERY_PROVIDERS.contains(owner) && accepts(QUERY_TERMINALS, name, arity)) read = true;
        else if (UPDATE_PROVIDERS.contains(owner) && accepts(UPDATE_TERMINALS, name, arity)) read = false;
        else return Optional.empty(); // A project override owns its own body.
        String verb = read ? (name.equals("count") ? "count" : name.equals("exists") ? "exists" : "select")
                : name.startsWith("remove") ? "delete" : name.startsWith("update") ? "update"
                : name.startsWith("saveOrUpdate") ? "upsert" : "insert";
        return Optional.of(new Operation(read ? "read" : "write", verb));
    }

    private static boolean accepts(Map<String,Set<Integer>> methods, String name, int arity) {
        return methods.getOrDefault(name, Set.of()).contains(arity);
    }

    static void addModels(Map<String,String> models) {
        for (String pkg : SERVICE_PACKAGES) {
            models.put(pkg + ".IService", interfaceModel());
            models.put(pkg + ".impl.ServiceImpl", implementationModel(pkg));
        }
    }

    static String implementationModel(String servicePackage) {
        return """
                public abstract class ServiceImpl<M extends com.baomidou.mybatisplus.core.mapper.BaseMapper<T>,T>
                    implements %s.IService<T> {
                  protected M baseMapper;
                  public M getBaseMapper(){return baseMapper;}
                  public Class<M> getMapperClass(){return null;}
                }
                """.formatted(servicePackage);
    }

    /** 53 IRepository overloads plus the four IService defaults, identical for both packages. */
    static String interfaceModel() {
        return """
                public interface IService<T> {
                  boolean save(T entity);
                  boolean saveBatch(java.util.Collection<T> entities);
                  boolean saveBatch(java.util.Collection<T> entities,int batchSize);
                  boolean saveOrUpdate(T entity);
                  boolean saveOrUpdateBatch(java.util.Collection<T> entities);
                  boolean saveOrUpdateBatch(java.util.Collection<T> entities,int batchSize);
                  boolean removeById(java.io.Serializable id);
                  boolean removeById(java.io.Serializable id,boolean useFill);
                  boolean removeById(T entity);
                  boolean removeByIds(java.util.Collection<?> ids);
                  boolean removeByIds(java.util.Collection<?> ids,boolean useFill);
                  boolean removeBatchByIds(java.util.Collection<?> ids);
                  boolean removeByMap(java.util.Map<String,Object> values);
                  boolean remove(com.baomidou.mybatisplus.core.conditions.Wrapper<T> wrapper);
                  boolean updateById(T entity);
                  boolean updateBatchById(java.util.Collection<T> entities);
                  boolean updateBatchById(java.util.Collection<T> entities,int batchSize);
                  boolean update(T entity,com.baomidou.mybatisplus.core.conditions.Wrapper<T> wrapper);
                  boolean update(com.baomidou.mybatisplus.core.conditions.Wrapper<T> wrapper);
                  T getById(java.io.Serializable id);
                  java.util.Optional<T> getOptById(java.io.Serializable id);
                  T getOne(com.baomidou.mybatisplus.core.conditions.Wrapper<T> wrapper);
                  T getOne(com.baomidou.mybatisplus.core.conditions.Wrapper<T> wrapper,boolean throwEx);
                  java.util.Optional<T> getOneOpt(com.baomidou.mybatisplus.core.conditions.Wrapper<T> wrapper);
                  java.util.Optional<T> getOneOpt(com.baomidou.mybatisplus.core.conditions.Wrapper<T> wrapper,boolean throwEx);
                  java.util.Map<String,Object> getMap(com.baomidou.mybatisplus.core.conditions.Wrapper<T> wrapper);
                  <V> V getObj(com.baomidou.mybatisplus.core.conditions.Wrapper<T> wrapper,java.util.function.Function<? super Object,V> mapper);
                  java.util.List<T> list();
                  java.util.List<T> list(com.baomidou.mybatisplus.core.conditions.Wrapper<T> wrapper);
                  java.util.List<T> list(com.baomidou.mybatisplus.core.metadata.IPage<T> page);
                  java.util.List<T> list(com.baomidou.mybatisplus.core.metadata.IPage<T> page,com.baomidou.mybatisplus.core.conditions.Wrapper<T> wrapper);
                  java.util.List<T> listByIds(java.util.Collection<? extends java.io.Serializable> ids);
                  java.util.List<T> listByMap(java.util.Map<String,Object> values);
                  java.util.List<java.util.Map<String,Object>> listMaps();
                  java.util.List<java.util.Map<String,Object>> listMaps(com.baomidou.mybatisplus.core.conditions.Wrapper<T> wrapper);
                  java.util.List<java.util.Map<String,Object>> listMaps(com.baomidou.mybatisplus.core.metadata.IPage<? extends java.util.Map<String,Object>> page);
                  java.util.List<java.util.Map<String,Object>> listMaps(com.baomidou.mybatisplus.core.metadata.IPage<? extends java.util.Map<String,Object>> page,com.baomidou.mybatisplus.core.conditions.Wrapper<T> wrapper);
                  <E> java.util.List<E> listObjs();
                  <E> java.util.List<E> listObjs(com.baomidou.mybatisplus.core.conditions.Wrapper<T> wrapper);
                  <V> java.util.List<V> listObjs(java.util.function.Function<? super Object,V> mapper);
                  <V> java.util.List<V> listObjs(com.baomidou.mybatisplus.core.conditions.Wrapper<T> wrapper,java.util.function.Function<? super Object,V> mapper);
                  long count();
                  long count(com.baomidou.mybatisplus.core.conditions.Wrapper<T> wrapper);
                  boolean exists(com.baomidou.mybatisplus.core.conditions.Wrapper<T> wrapper);
                  <E extends com.baomidou.mybatisplus.core.metadata.IPage<T>> E page(E page);
                  <E extends com.baomidou.mybatisplus.core.metadata.IPage<T>> E page(E page,com.baomidou.mybatisplus.core.conditions.Wrapper<T> wrapper);
                  <E extends com.baomidou.mybatisplus.core.metadata.IPage<java.util.Map<String,Object>>> E pageMaps(E page);
                  <E extends com.baomidou.mybatisplus.core.metadata.IPage<java.util.Map<String,Object>>> E pageMaps(E page,com.baomidou.mybatisplus.core.conditions.Wrapper<T> wrapper);
                  com.baomidou.mybatisplus.core.mapper.BaseMapper<T> getBaseMapper();
                  Class<T> getEntityClass();
                  com.baomidou.mybatisplus.extension.conditions.query.QueryChainWrapper<T> query();
                  com.baomidou.mybatisplus.extension.conditions.query.LambdaQueryChainWrapper<T> lambdaQuery();
                  com.baomidou.mybatisplus.extension.conditions.query.LambdaQueryChainWrapper<T> lambdaQuery(T entity);
                  com.baomidou.mybatisplus.extension.conditions.update.UpdateChainWrapper<T> update();
                  com.baomidou.mybatisplus.extension.conditions.update.LambdaUpdateChainWrapper<T> lambdaUpdate();
                  com.baomidou.mybatisplus.extension.kotlin.KtQueryChainWrapper<T> ktQuery();
                  com.baomidou.mybatisplus.extension.kotlin.KtUpdateChainWrapper<T> ktUpdate();
                }
                """;
    }

    static String queryTerminals() {
        return "public T one(){return null;} public java.util.Optional<T> oneOpt(){return null;} "
                + "public java.util.List<T> list(){return null;} public java.util.List<T> list(com.baomidou.mybatisplus.core.metadata.IPage<T> page){return null;} "
                + "public Long count(){return 0L;} public boolean exists(){return false;} "
                + "public <E extends com.baomidou.mybatisplus.core.metadata.IPage<T>> E page(E page){return page;}";
    }

    static String updateTerminals() {
        return "public boolean update(){return false;} public boolean update(T entity){return false;} public boolean remove(){return false;}";
    }
}
