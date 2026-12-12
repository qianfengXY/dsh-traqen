package io.traqen.javaindex;

import com.github.javaparser.StaticJavaParser;
import com.github.javaparser.ast.body.ClassOrInterfaceDeclaration;
import com.github.javaparser.ast.body.TypeDeclaration;
import com.github.javaparser.resolution.declarations.ResolvedReferenceTypeDeclaration;
import com.github.javaparser.resolution.model.typesystem.ReferenceTypeImpl;
import com.github.javaparser.resolution.types.ResolvedReferenceType;
import com.github.javaparser.resolution.types.ResolvedType;
import com.github.javaparser.symbolsolver.resolution.typesolvers.ReflectionTypeSolver;
import java.lang.reflect.Constructor;
import java.lang.reflect.Field;
import java.lang.reflect.InvocationTargetException;
import java.lang.reflect.Method;
import java.lang.reflect.Proxy;
import java.util.List;
import java.util.Map;
import org.junit.jupiter.api.Test;
import static org.junit.jupiter.api.Assertions.*;

class MapperEntityCacheTest {
    private static final String BASE = "com.baomidou.mybatisplus.core.mapper.BaseMapper";
    private final CallChainAnalyzer analyzer = new CallChainAnalyzer();

    private static final class CountedDeclaration extends ClassOrInterfaceDeclaration {
        int attempts;
        Throwable failure;
        List<ResolvedReferenceType> ancestors = List.of();
        CountedDeclaration() { setName("Fixture"); }
        @Override public ResolvedReferenceTypeDeclaration resolve() {
            return (ResolvedReferenceTypeDeclaration) Proxy.newProxyInstance(
                    ResolvedReferenceTypeDeclaration.class.getClassLoader(),
                    new Class<?>[] { ResolvedReferenceTypeDeclaration.class }, (proxy, method, args) -> {
                        if (!method.getName().equals("getAllAncestors")) throw new AssertionError(method.getName());
                        attempts++;
                        if (failure != null) throw failure;
                        return ancestors;
                    });
        }
    }
    private static ResolvedReferenceType reference(String name, List<ResolvedType> parameters) {
        return new ReferenceTypeImpl(new ReflectionTypeSolver(true).solveType("java.lang.String")) {
            @Override public String getQualifiedName() { return name; }
            @Override public List<ResolvedType> typeParametersValues() { return parameters; }
        };
    }
    private static ResolvedReferenceType mapper(String entity) {
        return reference(BASE, List.of(reference(entity, List.of())));
    }
    private Field field(String name) throws Exception {
        Field field = CallChainAnalyzer.class.getDeclaredField(name);
        field.setAccessible(true);
        return field;
    }
    @SuppressWarnings("unchecked")
    private Map<Object, String> cache() throws Exception {
        return (Map<Object, String>) field("mapperEntityNames").get(analyzer);
    }
    private int characters() throws Exception { return field("mapperEntityNameCharacters").getInt(analyzer); }
    private int maximum(String name) throws Exception { return field(name).getInt(null); }
    private Class<?> typeInfo() throws Exception {
        return Class.forName("io.traqen.javaindex.CallChainAnalyzer$TypeInfo");
    }
    private Object candidate(CountedDeclaration declaration) throws Exception {
        Constructor<?> constructor = typeInfo().getDeclaredConstructor(CallChainAnalyzer.class, String.class,
                String.class, TypeDeclaration.class, boolean.class);
        constructor.setAccessible(true);
        return constructor.newInstance(analyzer, "Fixture", "Fixture.java", declaration, false);
    }
    private String entity(Object type) throws Exception {
        Method method = CallChainAnalyzer.class.getDeclaredMethod("mapperEntity", typeInfo());
        method.setAccessible(true);
        return (String) method.invoke(analyzer, type);
    }

    @Test void successfulEmptyIsCachedAndNullDoesNoWork() throws Exception {
        CountedDeclaration declaration = new CountedDeclaration();
        declaration.ancestors = List.of(reference("demo.Dto", List.of()));
        Object type = candidate(declaration);
        assertEquals("", entity(type));
        assertEquals("", entity(type));
        assertEquals(1, declaration.attempts);
        assertEquals("", cache().get(type));
        assertEquals(0, characters());
        assertEquals("", entity(null));
        assertEquals(1, field("mapperEntityAttempts").getLong(analyzer));
        assertEquals(1, field("mapperEntityCacheHits").getLong(analyzer));
    }

    @Test void uniqueAndDuplicateEntitiesAreCachedWithoutConflatingTypeIdentities() throws Exception {
        CountedDeclaration first = new CountedDeclaration(), second = new CountedDeclaration();
        first.ancestors = List.of(mapper("demo.One"), mapper("demo.One"));
        second.ancestors = List.of(mapper("demo.Two"));
        Object one = candidate(first), two = candidate(second);
        assertEquals("demo.One", entity(one));
        assertEquals("demo.Two", entity(two));
        assertEquals("demo.One", entity(one));
        assertEquals("demo.Two", entity(two));
        assertEquals(1, first.attempts);
        assertEquals(1, second.attempts);
        assertEquals(2, cache().size());
        assertEquals("demo.One".length() + "demo.Two".length(), characters());
    }

    @Test void multipleEntitiesProduceACacheableSuccessfulEmpty() throws Exception {
        CountedDeclaration declaration = new CountedDeclaration();
        declaration.ancestors = List.of(mapper("demo.One"), mapper("demo.Two"));
        Object type = candidate(declaration);
        assertEquals("", entity(type));
        assertEquals("", entity(type));
        assertEquals(1, declaration.attempts);
        assertEquals("", cache().get(type));
    }

    @Test void runtimeAndStackOverflowFailuresAreRetriedAndNeverCached() throws Exception {
        CountedDeclaration declaration = new CountedDeclaration();
        Object type = candidate(declaration);
        declaration.failure = new IllegalStateException("synthetic missing ancestor");
        assertEquals("", entity(type));
        declaration.failure = new StackOverflowError("synthetic ancestor cycle");
        assertEquals("", entity(type));
        assertTrue(cache().isEmpty());
        assertEquals(0, characters());
        declaration.failure = null;
        declaration.ancestors = List.of(mapper("demo.One"));
        assertEquals("demo.One", entity(type));
        assertEquals("demo.One", entity(type));
        assertEquals(3, declaration.attempts);
        assertEquals(2, field("mapperEntityFailures").getLong(analyzer));
    }

    @Test void laterAncestorFailureCannotPublishAnEarlierEntity() throws Exception {
        CountedDeclaration declaration = new CountedDeclaration();
        ResolvedReferenceType broken = new ReferenceTypeImpl(new ReflectionTypeSolver(true).solveType("java.lang.String")) {
            @Override public String getQualifiedName() { throw new IllegalStateException("late ancestor"); }
        };
        declaration.ancestors = List.of(mapper("demo.One"), broken);
        Object type = candidate(declaration);
        assertEquals("", entity(type));
        assertEquals("", entity(type));
        assertTrue(cache().isEmpty());
        declaration.ancestors = List.of(mapper("demo.One"));
        assertEquals("demo.One", entity(type));
        assertEquals(3, declaration.attempts);
    }

    @Test void laterGenericFailureCannotPublishAnEarlierEntity() throws Exception {
        CountedDeclaration declaration = new CountedDeclaration();
        ResolvedReferenceType brokenParameter = new ReferenceTypeImpl(new ReflectionTypeSolver(true).solveType("java.lang.String")) {
            @Override public String getQualifiedName() { throw new IllegalStateException("late generic argument"); }
        };
        declaration.ancestors = List.of(reference(BASE, List.of(reference("demo.One", List.of()), brokenParameter)));
        Object type = candidate(declaration);
        assertEquals("", entity(type));
        assertTrue(cache().isEmpty());
        declaration.ancestors = List.of(mapper("demo.One"));
        assertEquals("demo.One", entity(type));
        assertEquals(2, declaration.attempts);
    }

    @Test void characterBudgetReturnsRealResultsWithoutPublishing() throws Exception {
        int used = maximum("MAX_MAPPER_ENTITY_CACHE_CHARACTERS") - 1;
        field("mapperEntityNameCharacters").setInt(analyzer, used);
        CountedDeclaration declaration = new CountedDeclaration();
        declaration.ancestors = List.of(mapper("demo.One"));
        Object type = candidate(declaration);
        assertEquals("demo.One", entity(type));
        assertEquals("demo.One", entity(type));
        assertEquals(2, declaration.attempts);
        assertTrue(cache().isEmpty());
        assertEquals(used, characters());
    }

    @Test void entryBudgetAlsoBoundsEmptyResults() throws Exception {
        int maximum = maximum("MAX_MAPPER_ENTITY_CACHE_ENTRIES");
        for (int i = 0; i < maximum; i++) cache().put(new Object(), "");
        CountedDeclaration declaration = new CountedDeclaration();
        Object type = candidate(declaration);
        assertEquals("", entity(type));
        assertEquals("", entity(type));
        declaration.ancestors = List.of(mapper("demo.One"));
        assertEquals("demo.One", entity(type));
        assertEquals(3, declaration.attempts);
        assertEquals(maximum, cache().size());
        assertFalse(cache().containsKey(type));
    }

    @Test void indexEntryClearsNamesAndCharacterBudget() throws Exception {
        CountedDeclaration declaration = new CountedDeclaration();
        declaration.ancestors = List.of(mapper("demo.One"));
        entity(candidate(declaration));
        Method index = CallChainAnalyzer.class.getDeclaredMethod("indexType", TypeDeclaration.class,
                String.class, String.class, boolean.class);
        index.setAccessible(true);
        index.invoke(analyzer, StaticJavaParser.parse("class Added {}").getType(0), "Added", "Added.java", false);
        assertTrue(cache().isEmpty());
        assertEquals(0, characters());
    }

    @Test void testStageClearsNamesAndCharacterBudgetBeforeReadingInputs() throws Exception {
        CountedDeclaration declaration = new CountedDeclaration();
        declaration.ancestors = List.of(mapper("demo.One"));
        entity(candidate(declaration));
        Method method = CallChainAnalyzer.class.getDeclaredMethod("withTests", TestSources.Inputs.class,
                CallChainAnalyzer.AnalysisResult.class);
        method.setAccessible(true);
        InvocationTargetException failure = assertThrows(InvocationTargetException.class,
                () -> method.invoke(analyzer, new Object[] { null, null }));
        assertInstanceOf(NullPointerException.class, failure.getCause());
        assertTrue(cache().isEmpty());
        assertEquals(0, characters());
    }
}
