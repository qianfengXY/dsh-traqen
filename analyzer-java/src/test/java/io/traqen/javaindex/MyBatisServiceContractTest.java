package io.traqen.javaindex;

import com.github.javaparser.JavaParser;
import com.github.javaparser.symbolsolver.resolution.typesolvers.CombinedTypeSolver;
import com.github.javaparser.symbolsolver.resolution.typesolvers.ReflectionTypeSolver;
import java.util.*;
import java.util.stream.Collectors;
import org.junit.jupiter.api.Test;
import static org.junit.jupiter.api.Assertions.*;

class MyBatisServiceContractTest {
    @Test void historicalNamespacesShareTheSame57EffectiveOverloads() {
        Map<String,String> models = new LinkedHashMap<>();
        MyBatisServiceContract.addModels(models);
        assertEquals(4, models.size());
        String oldApi = models.get("com.baomidou.mybatisplus.extension.service.IService");
        assertEquals(oldApi, models.get("com.baomidou.mybatisplus.spring.service.IService"));
        var api = new JavaParser().parse(oldApi).getResult().orElseThrow().getType(0).asClassOrInterfaceDeclaration();
        assertEquals(57, api.getMethods().size());
        Map<String,Long> overloads = api.getMethods().stream().collect(Collectors.groupingBy(m -> m.getNameAsString(), Collectors.counting()));
        Map<String,Long> expected = new TreeMap<>();
        for (String name : List.of("save", "saveOrUpdate", "removeByMap", "remove", "removeBatchByIds", "updateById", "getById", "getOptById", "getMap", "getObj", "listByIds", "listByMap", "exists", "getBaseMapper", "getEntityClass", "query", "lambdaUpdate", "ktQuery", "ktUpdate")) expected.put(name, 1L);
        for (String name : List.of("saveBatch", "saveOrUpdateBatch", "updateBatchById", "getOne", "getOneOpt", "count", "page", "pageMaps", "removeByIds", "lambdaQuery")) expected.put(name, 2L);
        expected.put("removeById", 3L);
        expected.put("update", 3L); // Two writes and the zero-argument builder.
        for (String name : List.of("list", "listMaps", "listObjs")) expected.put(name, 4L);
        assertEquals(expected, overloads);
        assertTrue(api.getMethodsByName("listObjs").stream().allMatch(m -> m.getTypeParameters().size() == 1));
        assertTrue(api.getMethodsByName("listByIds").get(0).getParameter(0).getTypeAsString().contains("? extends java.io.Serializable"));
        assertEquals("java.util.Optional<T>", api.getMethodsByName("getOptById").get(0).getTypeAsString());
    }

    @Test void serviceFactoriesAndUpdateChainTerminalHaveDifferentSemantics() {
        var solver = new CombinedTypeSolver(new ReflectionTypeSolver());
        FrameworkInference.install(solver);
        for (String pkg : MyBatisServiceContract.SERVICE_PACKAGES) {
            var methods = solver.solveType(pkg + ".IService").getDeclaredMethods();
            assertEquals(57, methods.size());
            assertEquals(29, methods.stream().filter(m -> MyBatisServiceContract.operation(m).map(o -> o.operation().equals("read")).orElse(false)).count());
            assertEquals(19, methods.stream().filter(m -> MyBatisServiceContract.operation(m).map(o -> o.operation().equals("write")).orElse(false)).count());
            var factory = methods.stream().filter(m -> m.getName().equals("update") && m.getNumberOfParams() == 0).findFirst().orElseThrow();
            assertTrue(MyBatisServiceContract.operation(factory).isEmpty());
        }
        var terminal = solver.solveType(MyBatisServiceContract.LAMBDA_UPDATE).getDeclaredMethods().stream()
                .filter(m -> m.getName().equals("update") && m.getNumberOfParams() == 0).findFirst().orElseThrow();
        assertEquals("write", MyBatisServiceContract.operation(terminal).orElseThrow().operation());
    }

    @Test void receiverBindingProvesThePinnedSolversFalseGenericSelectionInapplicable() {
        var solver = new CombinedTypeSolver(new ReflectionTypeSolver(true));
        FrameworkInference.install(solver);
        var parser = new JavaParser(new com.github.javaparser.ParserConfiguration().setSymbolResolver(new com.github.javaparser.symbolsolver.JavaSymbolSolver(solver)));
        var unit = parser.parse("class Probe {com.baomidou.mybatisplus.spring.service.IService<String> service; void run(){service.removeById(1L);}}").getResult().orElseThrow();
        var call = unit.findFirst(com.github.javaparser.ast.expr.MethodCallExpr.class).orElseThrow();
        var declaration = call.resolve();
        var receiver = call.getScope().orElseThrow().calculateResolvedType().asReferenceType();
        var formal = receiver.useThisTypeParametersOnTheGivenType(declaration.getParam(0).getType());
        var actual = call.getArgument(0).calculateResolvedType();
        var boxed = new com.github.javaparser.resolution.model.typesystem.ReferenceTypeImpl(solver.solveType("java.lang.Long"));
        // 3.26.3 selects removeById(T), although T is String, not long or Long.
        assertEquals("T", declaration.getParam(0).getType().describe());
        assertEquals("java.lang.String", formal.describe());
        assertEquals("long", actual.describe());
        assertFalse(formal.isAssignableBy(actual));
        assertFalse(formal.isAssignableBy(boxed));
        var corrected = com.github.javaparser.symbolsolver.javaparsermodel.JavaParserFactory.getContext(call,solver)
                .solveMethodAsUsage(call.getNameAsString(), new ArrayList<>(List.of(boxed))).orElseThrow();
        assertEquals("java.io.Serializable", corrected.getParamType(0).describe());
    }

    @Test void exactFqnsDetermineEntityPositionIncludingRealRepositoryParents() {
        for (String pkg : MyBatisServiceContract.SERVICE_PACKAGES) {
            assertEquals(0, MyBatisServiceContract.entityParameter(pkg + ".IService"));
            assertEquals(1, MyBatisServiceContract.entityParameter(pkg + ".impl.ServiceImpl"));
        }
        assertEquals(0, MyBatisServiceContract.entityParameter(MyBatisServiceContract.REPOSITORY));
        for (String name : List.of(MyBatisServiceContract.ABSTRACT_REPOSITORY, MyBatisServiceContract.LEGACY_CRUD, MyBatisServiceContract.SPRING_CRUD)) assertEquals(1, MyBatisServiceContract.entityParameter(name));
        for (String name : List.of("example.IService", "example.ServiceImpl", "example.CrudRepository", "example.ChainQuery")) assertFalse(MyBatisServiceContract.provider(name));
    }
}
