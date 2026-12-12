package io.traqen.javaindex;

import com.github.javaparser.ast.CompilationUnit;
import com.github.javaparser.ast.body.*;
import java.io.IOException;
import java.nio.file.*;
import java.nio.file.attribute.BasicFileAttributes;
import java.util.*;

/** Opt-in metadata sidecar. Never enters the index, resolver or content fingerprints. */
final class ProgressEvents {
    private static final ThreadLocal<ProgressEvents> ACTIVE = new ThreadLocal<>();
    private final Path output, root;
    private final Set<Path> files = new HashSet<>(), parsed = new HashSet<>();
    private final Map<String,Object> stages = new LinkedHashMap<>(), scale = new LinkedHashMap<>();
    private long lastWrite, classes, interfaces, methods, errors;
    private ProgressEvents(Path output, Path root) { this.output=output;this.root=root; }
    static void reset(){ACTIVE.remove();}
    static void begin(Path output,Path root,List<String> roots,List<String> tests)throws IOException {
        ProgressEvents p=new ProgressEvents(output,root);ACTIVE.set(p);
        Set<String> all=new TreeSet<>(roots);all.addAll(tests);
        for(String name:all){Path dir=root.resolve(name).normalize();if(!dir.startsWith(root)||!name.replace('\\','/').matches("(?:.*/)?src/(?:main|test)/java(?:/.*)?"))throw new IOException("Invalid progress source root");
            Path check=root;for(Path part:root.relativize(dir)){check=check.resolve(part);if(Files.isSymbolicLink(check))throw new IOException("Progress source links forbidden");}
            Files.walkFileTree(dir,new SimpleFileVisitor<>(){@Override public FileVisitResult visitFile(Path file,BasicFileAttributes a)throws IOException{if(a.isSymbolicLink())throw new IOException("Progress source links forbidden");if(a.isRegularFile()&&file.toString().endsWith(".java"))p.files.add(file.normalize());return FileVisitResult.CONTINUE;}});
        }
        p.scale.put("javaFiles",p.files.size());stage("parse-registration","running");stage("entry-data","running");
    }
    static void parsed(Path file,CompilationUnit unit){ProgressEvents p=ACTIVE.get();if(p==null||!p.parsed.add(file.toAbsolutePath().normalize()))return;
        if(unit==null)p.errors++;else{p.classes+=unit.findAll(ClassOrInterfaceDeclaration.class).stream().filter(c->!c.isInterface()).count()+unit.findAll(EnumDeclaration.class).size()+unit.findAll(RecordDeclaration.class).size();p.interfaces+=unit.findAll(ClassOrInterfaceDeclaration.class).stream().filter(ClassOrInterfaceDeclaration::isInterface).count();p.methods+=unit.findAll(MethodDeclaration.class).size();}
        p.scale.put("classes",p.classes);p.scale.put("javaInterfaces",p.interfaces);p.scale.put("methods",p.methods);p.scale.put("parseErrorFiles",p.errors);
        @SuppressWarnings("unchecked") Map<String,Object> s=(Map<String,Object>)p.stages.get("parse-registration");s.put("completed",p.parsed.size());s.put("total",p.files.size());if(p.parsed.size()>=p.files.size()){s.put("state","done");s.put("finishedAt",System.currentTimeMillis());}p.write(false);
    }
    static void stage(String id,String state){ProgressEvents p=ACTIVE.get();if(p==null)return;long now=System.currentTimeMillis();
        @SuppressWarnings("unchecked") Map<String,Object> s=(Map<String,Object>)p.stages.computeIfAbsent(id,k->new LinkedHashMap<>(Map.of("id",id,"startedAt",now)));s.put("state",state);if(state.equals("done"))s.put("finishedAt",now);p.write(true);
    }
    /** Fixed numeric diagnostics only; never part of the index or resolver decisions. */
    static void symbolMetrics(long candidateVisits,long ancestorAttempts,long ancestorFailures,long ancestorNegativeHits,long subtypeMemoHits){
        ProgressEvents p=ACTIVE.get();if(p==null)return;
        p.scale.put("implementationCandidateVisits",candidateVisits);
        p.scale.put("implementationAncestorAttempts",ancestorAttempts);
        p.scale.put("implementationAncestorFailures",ancestorFailures);
        p.scale.put("implementationAncestorNegativeHits",ancestorNegativeHits);
        p.scale.put("implementationSubtypeMemoHits",subtypeMemoHits);
        p.write(false);
    }
    static void mapperMetrics(long attempts,long hits,long failures){
        ProgressEvents p=ACTIVE.get();if(p==null)return;
        p.scale.put("mapperEntityAttempts",attempts);
        p.scale.put("mapperEntityCacheHits",hits);
        p.scale.put("mapperEntityFailures",failures);
        p.write(false);
    }
    static void finish(Map<String,Object> document){ProgressEvents p=ACTIVE.get();if(p==null)return;
        List<?> nodes=(List<?>)document.getOrDefault("nodes",List.of());for(String kind:List.of("http","job","table","test")){long count=nodes.stream().filter(n->n instanceof Map<?,?> m&&(kind.equals(m.get("protocol"))&&"entrypoint".equals(m.get("kind"))||kind.equals(m.get("kind")))).count();p.scale.put(switch(kind){case"http"->"httpEndpoints";case"job"->"scheduledJobs";case"table"->"tables";default->"tests";},count);}
        stage("parse-registration","done");if(p.stages.containsKey("symbol-linking"))stage("symbol-linking","done");stage("entry-data","done");p.write(true);ACTIVE.remove();
    }
    private void write(boolean force){long now=System.currentTimeMillis();if(!force&&now-lastWrite<150)return;lastWrite=now;try{Main.writeAtomically(output,IndexDocument.bytes(IndexDocument.object("version",1,"updatedAt",now,"scale",scale,"stages",stages.values().stream().toList())));}catch(IOException e){throw new java.io.UncheckedIOException("Progress sidecar unavailable",e);}}
}
