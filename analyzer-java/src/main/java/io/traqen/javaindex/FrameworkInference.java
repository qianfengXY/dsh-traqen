package io.traqen.javaindex;

import com.github.javaparser.JavaParser;
import com.github.javaparser.ParserConfiguration;
import com.github.javaparser.ast.body.ClassOrInterfaceDeclaration;
import com.github.javaparser.symbolsolver.JavaSymbolSolver;
import com.github.javaparser.symbolsolver.javaparsermodel.declarations.JavaParserInterfaceDeclaration;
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
        models.put("com.baomidou.mybatisplus.core.conditions.Wrapper", "public interface Wrapper<T> {}");
        models.put("com.baomidou.mybatisplus.core.toolkit.support.SFunction", "public interface SFunction<T,R> extends java.util.function.Function<T,R>, java.io.Serializable {}");
        models.put("com.baomidou.mybatisplus.core.mapper.BaseMapper", """
                public interface BaseMapper<T> {
                  int insert(T entity);
                  int updateById(T entity);
                  int deleteById(java.io.Serializable id);
                  int delete(com.baomidou.mybatisplus.core.conditions.Wrapper<T> wrapper);
                  int update(T entity, com.baomidou.mybatisplus.core.conditions.Wrapper<T> wrapper);
                  T selectById(java.io.Serializable id);
                  T selectOne(com.baomidou.mybatisplus.core.conditions.Wrapper<T> wrapper);
                  Long selectCount(com.baomidou.mybatisplus.core.conditions.Wrapper<T> wrapper);
                  java.util.List<T> selectList(com.baomidou.mybatisplus.core.conditions.Wrapper<T> wrapper);
                  java.util.List<T> selectByIds(java.util.Collection<? extends java.io.Serializable> ids);
                  java.util.List<T> selectBatchIds(java.util.Collection<? extends java.io.Serializable> ids);
                }
                """);
        models.put("com.github.yulichang.base.MPJBaseMapper", "public interface MPJBaseMapper<T> extends com.baomidou.mybatisplus.core.mapper.BaseMapper<T> {}");
        var memory = new MemoryTypeSolver();
        var parser = new JavaParser(new ParserConfiguration().setSymbolResolver(new JavaSymbolSolver(solver)));
        List<String> supplied = new ArrayList<>();
        for (var model : models.entrySet()) {
            if (solver.tryToSolveType(model.getKey()).isSolved()) continue;
            String pkg = model.getKey().substring(0, model.getKey().lastIndexOf('.'));
            var unit = parser.parse("package " + pkg + "; " + model.getValue()).getResult().orElseThrow();
            var type = (ClassOrInterfaceDeclaration) unit.getType(0);
            memory.addDeclaration(model.getKey(), new JavaParserInterfaceDeclaration(type, solver));
            supplied.add(model.getKey());
        }
        // Adding after every declaration is registered invalidates the combined solver's
        // negative lookups used above. An empty cached lookup must not hide a new model.
        solver.add(memory);
        return List.copyOf(supplied);
    }
}
