package io.traqen.javaindex;

import com.github.javaparser.ast.body.*;
import com.github.javaparser.ast.expr.*;
import com.github.javaparser.resolution.declarations.ResolvedMethodDeclaration;
import com.github.javaparser.resolution.types.*;
import java.util.*;
import static io.traqen.javaindex.IndexDocument.object;

/** Call-site service contracts. A builder factory alone is NOT a database operation. */
final class MyBatisServiceOperations {
    static final String SERVICE="com.baomidou.mybatisplus.extension.service.IService";
    static final String IMPL="com.baomidou.mybatisplus.extension.service.impl.ServiceImpl";
    static final String QUERY="com.baomidou.mybatisplus.extension.conditions.query.LambdaQueryChainWrapper";
    static final String UPDATE="com.baomidou.mybatisplus.extension.conditions.update.LambdaUpdateChainWrapper";
    private static final Set<String> PROVIDERS=Set.of(SERVICE,IMPL,QUERY,UPDATE);
    private static final Set<String> READ=Set.of("getById","getOne","getMap","getObj","list","listByIds","listByMap","listMaps","listObjs","page","pageMaps","count");
    private static final Set<String> WRITE=Set.of("save","saveBatch","saveOrUpdate","saveOrUpdateBatch","removeById","removeByIds","removeByMap","remove","updateById","updateBatchById","update");
    record Site(String caller,String file,MethodDeclaration method,MethodCallExpr call,ResolvedReferenceType receiver,ResolvedMethodDeclaration declaration) { }
    private MyBatisServiceOperations() { }
    static boolean provider(String name) { return PROVIDERS.contains(name); }
    static void enrich(Map<String,Object> document,DataOperationAdapter.Context context,List<Site> sites) {
        List<Map<String,Object>> nodes=maps(document.get("nodes")), edges=maps(document.get("edges"));
        List<Map<String,Object>> diagnostics=maps(document.get("diagnostics"));
        Map<String,Map<String,Object>> byId=new TreeMap<>();for(var node:nodes)byId.put((String)node.get("id"),node);
        for(Site site:sites) {
            String name=site.call().getNameAsString();
            if(!READ.contains(name)&&!WRITE.contains(name)&&!Set.of("one","exists").contains(name))continue;
            List<ResolvedReferenceType> ancestry=new ArrayList<>();ancestry.add(site.receiver());
            try{ancestry.addAll(site.receiver().getAllAncestors());}catch(RuntimeException|StackOverflowError failure){continue;}
            List<ResolvedReferenceType> bases=ancestry.stream().filter(t->PROVIDERS.contains(t.getQualifiedName())).toList();
            if(bases.isEmpty())continue;
            ResolvedMethodDeclaration declaration=site.declaration();
            String declaredBy=declaration.declaringType().getQualifiedName();
            if(!PROVIDERS.contains(declaredBy))continue; // A project override owns its own body.
            if(Set.of("one","exists").contains(name)&&!QUERY.equals(declaredBy))continue;
            SortedSet<String> entities=new TreeSet<>();
            for(var base:bases) {
                List<ResolvedType> values=base.typeParametersValues();
                int position=IMPL.equals(base.getQualifiedName())?1:0;
                if(values.size()>position&&values.get(position).isReferenceType())entities.add(values.get(position).asReferenceType().getQualifiedName());
            }
            DataOperationAdapter.Source source=entities.size()==1?context.sources().get(entities.first()):null;
            String table=source==null?null:table(context,source);
            Map<String,Object> at=MyBatisDataOperationAdapter.evidence(site.file(),site.call());
            if(table==null) {
                diagnostics.add(object("code","CALL_UNRESOLVED","message","Service entity/table could not be proven; no data access is inferred.","reason","SERVICE_ENTITY_OR_TABLE_UNRESOLVED","expression",site.receiver().getQualifiedName()+"."+name+"(…)","evidence",at));
                continue;
            }
            boolean read=READ.contains(name)||Set.of("one","exists").contains(name);
            String operation=read?"read":"write",verb=read?(name.equals("count")?"count":name.equals("exists")?"exists":"select")
                    :name.startsWith("remove")?"delete":name.startsWith("update")?"update":name.startsWith("saveOrUpdate")?"upsert":"insert";
            List<String> params=new ArrayList<>();
            for(int i=0;i<declaration.getNumberOfParams();i++) {
                try{ResolvedType p=declaration.getParam(i).getType();params.add(p.isTypeVariable()?source.name():p.describe());}
                catch(RuntimeException|StackOverflowError failure){params.add("?");}
            }
            String owner=site.receiver().describe(), id="dataop:"+owner+"#"+name+"("+String.join(",",params)+")";
            Map<String,Object> fact=object("verb",verb,"operation",operation,"table","table:"+table,"entity",source.name(),"conditions",List.of(),"conditionsComplete",false,"style","inherited","evidence",at,
                    "unresolved",List.of("Framework service contract; wrapper, batch and runtime branch details are not expanded"));
            var node=object("id",id,"kind","data_operation","owner",owner,"name",name,"declared",false,"provider",declaredBy,"adapter","mybatis-plus","paramTypes",params,"evidence",at,"dataOperation",fact);
            byId.putIfAbsent(id,node);
            byId.putIfAbsent("table:"+table,object("id","table:"+table,"kind","table","name",table,"evidence",tableEvidence(context,source)));
            edge(edges,site.caller(),id,"calls",at,null);
            edge(edges,id,"table:"+table,"accesses",at,operation);
        }
        edges.sort(Comparator.comparing(e->e.get("from")+"\u0000"+e.get("to")+"\u0000"+e.get("kind")));
        document.put("nodes",new ArrayList<>(byId.values()));document.put("edges",edges);document.put("diagnostics",diagnostics);
    }
    private static String table(DataOperationAdapter.Context context,DataOperationAdapter.Source source) {
        for(var annotation:source.ast().getAnnotations())if(isTableName(context,source,annotation)) {
            Expression value=annotation instanceof SingleMemberAnnotationExpr a?a.getMemberValue():annotation instanceof NormalAnnotationExpr a?a.getPairs().stream().filter(p->p.getNameAsString().equals("value")).map(MemberValuePair::getValue).findFirst().orElse(null):null;
            if(value instanceof StringLiteralExpr literal&&!literal.asString().isBlank())return literal.asString();
        }
        return null;
    }
    private static boolean isTableName(DataOperationAdapter.Context context,DataOperationAdapter.Source source,AnnotationExpr annotation) {
        String qualified="com.baomidou.mybatisplus.annotation.TableName", written=annotation.getNameAsString();
        try { return annotation.resolve().getQualifiedName().equals(qualified); } catch(RuntimeException|StackOverflowError missingLibrary) { /* Exact imports below. */ }
        if(written.equals(qualified))return true;
        if(!written.equals("TableName"))return false;
        var unit=source.ast().findCompilationUnit().orElseThrow();
        if(unit.getTypes().stream().anyMatch(t->t.getNameAsString().equals("TableName")))return false;
        var explicit=unit.getImports().stream().filter(i->!i.isStatic()&&!i.isAsterisk()&&i.getName().getIdentifier().equals("TableName")).toList();
        if(!explicit.isEmpty())return explicit.size()==1&&explicit.get(0).getNameAsString().equals(qualified);
        String pkg=unit.getPackageDeclaration().map(p->p.getNameAsString()+".").orElse("");
        if(context.sources().containsKey(pkg+"TableName"))return false;
        if(unit.getImports().stream().anyMatch(i->!i.isStatic()&&i.isAsterisk()&&!i.getNameAsString().equals("com.baomidou.mybatisplus.annotation")&&context.sources().containsKey(i.getNameAsString()+".TableName")))return false;
        return unit.getImports().stream().anyMatch(i->!i.isStatic()&&i.isAsterisk()&&i.getNameAsString().equals("com.baomidou.mybatisplus.annotation"));
    }
    private static Map<String,Object> tableEvidence(DataOperationAdapter.Context context,DataOperationAdapter.Source source) {
        var annotation=source.ast().getAnnotations().stream().filter(a->isTableName(context,source,a)).findFirst().orElseThrow();
        return MyBatisDataOperationAdapter.evidence(source.file(),annotation);
    }
    private static void edge(List<Map<String,Object>> edges,String from,String to,String kind,Map<String,Object> at,String operation) {
        Map<String,Object> old=edges.stream().filter(e->from.equals(e.get("from"))&&to.equals(e.get("to"))&&kind.equals(e.get("kind"))).findFirst().orElse(null);
        if(old==null){old=object("from",from,"to",to,"kind",kind,"provenance","derived","certainty","certain","evidence",at);if(operation!=null)old.put("operation",operation);edges.add(old);}
        else if(!at.equals(old.get("evidence"))) {
            List<Map<String,Object>> all=new ArrayList<>();all.add(cast(old.get("evidence")));if(old.get("evidences") instanceof List<?> values)for(Object value:values)if(!all.contains(value))all.add(cast(value));if(!all.contains(at))all.add(at);old.put("evidences",all);
        }
    }
    @SuppressWarnings("unchecked") private static Map<String,Object> cast(Object value){return(Map<String,Object>)value;}
    @SuppressWarnings("unchecked") private static List<Map<String,Object>> maps(Object value){return new ArrayList<>((List<Map<String,Object>>)value);}
}
