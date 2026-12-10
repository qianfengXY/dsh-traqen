package io.traqen.javaindex;

import com.github.javaparser.JavaParser;
import com.github.javaparser.ParserConfiguration;
import com.github.javaparser.ast.body.ClassOrInterfaceDeclaration;
import com.github.javaparser.symbolsolver.JavaSymbolSolver;
import com.github.javaparser.symbolsolver.javaparsermodel.declarations.JavaParserInterfaceDeclaration;
import com.github.javaparser.symbolsolver.javaparsermodel.declarations.JavaParserClassDeclaration;
import com.github.javaparser.symbolsolver.javaparsermodel.declarations.JavaParserAnnotationDeclaration;
import com.github.javaparser.symbolsolver.resolution.typesolvers.CombinedTypeSolver;
import com.github.javaparser.symbolsolver.resolution.typesolvers.MemoryTypeSolver;
import java.util.*;

/** Opt-in, version-bounded library contracts, not execution or repository configuration.
 * Real source/JAR declarations always win. No repository name or package prefix is used.
 */
final class FrameworkInference {
    private FrameworkInference() { }
    static List<String> install(CombinedTypeSolver solver) {
        var models = new LinkedHashMap<String, String>();
        models.put("com.baomidou.mybatisplus.annotation.TableName", "public @interface TableName { String value() default \"\"; }");
        // Official AR ancestry only: complete entity type context, never infer AR SQL/CRUD.
        models.put("com.baomidou.mybatisplus.extension.activerecord.AbstractModel", "public abstract class AbstractModel<T extends AbstractModel<?>> implements java.io.Serializable {}");
        for (String pkg : List.of("com.baomidou.mybatisplus.extension.activerecord", "com.baomidou.mybatisplus.spring.activerecord"))
            models.put(pkg + ".Model", "public abstract class Model<T extends Model<?>> extends com.baomidou.mybatisplus.extension.activerecord.AbstractModel<T> {}");
        models.put("com.baomidou.mybatisplus.core.conditions.Wrapper", "public interface Wrapper<T> {}");
        models.put("com.baomidou.mybatisplus.core.toolkit.support.SFunction", "public interface SFunction<T,R> extends java.util.function.Function<T,R>, java.io.Serializable {}");
        models.put("com.baomidou.mybatisplus.core.mapper.BaseMapper", """
                public interface BaseMapper<T> {
                  int insert(T entity);
                  int updateById(T entity);
                  int deleteById(java.io.Serializable id);
                  int delete(com.baomidou.mybatisplus.core.conditions.Wrapper<T> wrapper);
                  int deleteByIds(java.util.Collection<?> ids);
                  int deleteByIds(java.util.Collection<?> ids, boolean useFill);
                  int deleteBatchIds(java.util.Collection<?> ids);
                  int deleteByMap(java.util.Map<String,Object> values);
                  int update(T entity, com.baomidou.mybatisplus.core.conditions.Wrapper<T> wrapper);
                  T selectById(java.io.Serializable id);
                  T selectOne(com.baomidou.mybatisplus.core.conditions.Wrapper<T> wrapper);
                  Long selectCount(com.baomidou.mybatisplus.core.conditions.Wrapper<T> wrapper);
                  java.util.List<T> selectList(com.baomidou.mybatisplus.core.conditions.Wrapper<T> wrapper);
                  java.util.List<T> selectByIds(java.util.Collection<? extends java.io.Serializable> ids);
                  java.util.List<T> selectBatchIds(java.util.Collection<? extends java.io.Serializable> ids);
                  java.util.List<T> selectByMap(java.util.Map<String,Object> values);
                  java.util.List<java.util.Map<String,Object>> selectMaps(com.baomidou.mybatisplus.core.conditions.Wrapper<T> wrapper);
                  <E> java.util.List<E> selectObjs(com.baomidou.mybatisplus.core.conditions.Wrapper<T> wrapper);
                  <P extends com.baomidou.mybatisplus.core.metadata.IPage<T>> P selectPage(P page, com.baomidou.mybatisplus.core.conditions.Wrapper<T> wrapper);
                  boolean exists(com.baomidou.mybatisplus.core.conditions.Wrapper<T> wrapper);
                }
                """);
        models.put("com.github.yulichang.base.MPJBaseMapper", "public interface MPJBaseMapper<T> extends com.baomidou.mybatisplus.core.mapper.BaseMapper<T> {}");
        models.put("com.baomidou.mybatisplus.core.metadata.IPage", "public interface IPage<T> { java.util.List<T> getRecords(); }");
        models.put("com.baomidou.mybatisplus.extension.plugins.pagination.Page", "public class Page<T> implements com.baomidou.mybatisplus.core.metadata.IPage<T> { public Page(long current,long size){} public java.util.List<T> getRecords(){return null;} }");
        MyBatisServiceContract.addModels(models);
        models.put("com.baomidou.mybatisplus.core.conditions.query.QueryWrapper", "public class QueryWrapper<T> implements com.baomidou.mybatisplus.core.conditions.Wrapper<T> { public com.baomidou.mybatisplus.core.conditions.query.LambdaQueryWrapper<T> lambda(){return null;} public QueryWrapper<T> eq(String field,Object value){return this;} }");
        models.put("com.baomidou.mybatisplus.core.conditions.query.LambdaQueryWrapper", lambdaWrapper("LambdaQueryWrapper", ""));
        models.put("com.baomidou.mybatisplus.core.conditions.update.LambdaUpdateWrapper", lambdaWrapper("LambdaUpdateWrapper", ""));
        models.put(MyBatisServiceContract.LAMBDA_QUERY, lambdaWrapper("LambdaQueryChainWrapper", MyBatisServiceContract.queryTerminals()));
        models.put(MyBatisServiceContract.LAMBDA_UPDATE, lambdaWrapper("LambdaUpdateChainWrapper", MyBatisServiceContract.updateTerminals()));
        models.put(MyBatisServiceContract.QUERY, wrapper("QueryChainWrapper", MyBatisServiceContract.queryTerminals(), "String"));
        models.put(MyBatisServiceContract.UPDATE, wrapper("UpdateChainWrapper", MyBatisServiceContract.updateTerminals(), "String"));
        // Java service factories can return these types even when no Kotlin source is scanned.
        models.put(MyBatisServiceContract.KT_QUERY, "public class KtQueryChainWrapper<T> {" + MyBatisServiceContract.queryTerminals() + "}");
        models.put(MyBatisServiceContract.KT_UPDATE, "public class KtUpdateChainWrapper<T> {" + MyBatisServiceContract.updateTerminals() + "}");
        var memory = new MemoryTypeSolver();
        var parser = new JavaParser(new ParserConfiguration().setSymbolResolver(new JavaSymbolSolver(solver)));
        List<String> supplied = new ArrayList<>();
        for (var model : models.entrySet()) {
            if (solver.tryToSolveType(model.getKey()).isSolved()) continue;
            String pkg = model.getKey().substring(0, model.getKey().lastIndexOf('.'));
            var unit = parser.parse("package " + pkg + "; " + model.getValue()).getResult().orElseThrow();
            var type = unit.getType(0);
            if (type.isAnnotationDeclaration()) memory.addDeclaration(model.getKey(),new JavaParserAnnotationDeclaration(type.asAnnotationDeclaration(),solver));
            else {
                var declaration=type.asClassOrInterfaceDeclaration();
                memory.addDeclaration(model.getKey(), declaration.isInterface() ? new JavaParserInterfaceDeclaration(declaration, solver)
                        : new JavaParserClassDeclaration(declaration, solver));
            }
            supplied.add(model.getKey());
        }
        // Adding after every declaration is registered invalidates the combined solver's
        // negative lookups used above. An empty cached lookup must not hide a new model.
        solver.add(memory);
        return List.copyOf(supplied);
    }
    private static String lambdaWrapper(String name, String terminals) {
        return wrapper(name, terminals, "com.baomidou.mybatisplus.core.toolkit.support.SFunction<T,?>");
    }
    private static String wrapper(String name, String terminals, String columnType) {
        StringBuilder text = new StringBuilder("public class " + name + "<T> implements com.baomidou.mybatisplus.core.conditions.Wrapper<T> {");
        for (String method : List.of("eq", "ne", "gt", "ge", "lt", "le", "like", "set")) {
            String params = columnType + " field,Object value";
            text.append("public ").append(name).append("<T> ").append(method).append('(').append(params).append("){return this;}");
            text.append("public ").append(name).append("<T> ").append(method).append("(boolean condition,").append(params).append("){return this;}");
        }
        text.append("public ").append(name).append("<T> or(){return this;}");
        text.append("public ").append(name).append("<T> in(").append(columnType).append(" field,java.util.Collection<?> values){return this;}");
        return text.append(terminals).append('}').toString();
    }
}
