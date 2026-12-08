package io.traqen.javaindex;

import com.fasterxml.jackson.databind.*;
import com.github.javaparser.*;
import com.github.javaparser.ast.*;
import com.github.javaparser.ast.body.*;
import com.github.javaparser.ast.expr.*;
import com.github.javaparser.ast.stmt.BlockStmt;
import java.io.IOException;
import java.nio.file.*;
import java.util.*;
import static io.traqen.javaindex.IndexDocument.object;

/** Source-only API/name/method summaries. No symbol resolution or project execution. */
final class FileFacts {
    private static final ObjectMapper JSON = new ObjectMapper().enable(DeserializationFeature.FAIL_ON_TRAILING_TOKENS);
    private FileFacts() { }
    static void run(String[] args) throws IOException {
        Map<String,String> options = new HashMap<>();
        for (int i=1;i<args.length;i+=2) {
            if (i+1==args.length || !Set.of("--repo-root","--files-file","--out").contains(args[i]) || options.put(args[i],args[i+1])!=null)
                throw new IllegalArgumentException("file-facts --repo-root DIR --files-file JSON --out JSON");
        }
        if(options.size()!=3) throw new IllegalArgumentException("file-facts requires repo, file list and output");
        Path workspace=Path.of(System.getProperty("traqen.workspace",System.getProperty("user.dir"))).toRealPath();
        Path root=checked(Path.of(options.get("--repo-root")),workspace);
        Path input=checked(Path.of(options.get("--files-file")),workspace);
        Path output=Path.of(options.get("--out")).toAbsolutePath().normalize();
        checked(output.getParent(),workspace);
        if(output.startsWith(root)||output.startsWith(workspace.resolve("corpus"))||output.equals(input)||Files.isSymbolicLink(output))
            throw new IOException("Facts output must not overwrite source/input");
        JsonNode names=JSON.readTree(Files.readString(input));
        if(!names.isArray())throw new IOException("Files must be an array");
        SortedMap<String,Object> result=new TreeMap<>();
        JavaParser parser=new JavaParser(new ParserConfiguration().setLanguageLevel(ParserConfiguration.LanguageLevel.JAVA_21));
        for(JsonNode name:names) {
            if(!name.isTextual()||!name.asText().matches("(?:[^/]+/)*src/(?:main|test)/java/.+\\.java")||name.asText().contains("\\"))throw new IOException("Unauthorized Java filename");
            Path relative=Path.of(name.asText());
            for(Path p:relative)if(Set.of("..",".",".git","target").contains(p.toString()))throw new IOException("Unsafe Java filename");
            Path file=checked(root.resolve(relative),root);
            ParseResult<CompilationUnit> parsed=parser.parse(file);
            if(!parsed.isSuccessful()||parsed.getResult().isEmpty()) {
                result.put(name.asText(),object("supported",false,"reason","parse-error"));continue;
            }
            result.put(name.asText(),facts(parsed.getResult().orElseThrow()));
        }
        Main.writeAtomically(output,IndexDocument.bytes(object("files",result)));
    }
    private static Path checked(Path path,Path root)throws IOException {
        path=path.toAbsolutePath().normalize();
        if(!path.startsWith(root))throw new IOException("Path outside authorized root");
        Path p=root;
        for(Path part:root.relativize(path)){p=p.resolve(part);if(Files.isSymbolicLink(p))throw new IOException("Symbolic links forbidden");}
        return path.toRealPath();
    }
    static Map<String,Object> facts(CompilationUnit unit) {
        CompilationUnit api=unit.clone();
        api.findAll(MethodDeclaration.class).forEach(MethodDeclaration::removeBody);
        api.findAll(ConstructorDeclaration.class).forEach(c->c.setBody(new BlockStmt()));
        api.findAll(InitializerDeclaration.class).forEach(c->c.setBody(new BlockStmt()));
        api.getImports().clear(); // imports are hashed separately: resolution may change without API changes.
        SortedSet<String> used=new TreeSet<>(),declared=new TreeSet<>(),parents=new TreeSet<>(),types=new TreeSet<>();
        unit.findAll(SimpleName.class).forEach(n->used.add(n.asString()));
        unit.findAll(Name.class).forEach(n->{used.add(n.asString());used.add(n.getIdentifier());});
        unit.findAll(com.github.javaparser.ast.type.ClassOrInterfaceType.class).forEach(n->used.add(n.asString()));
        String pkg=unit.getPackageDeclaration().map(p->p.getNameAsString()+".").orElse("");
        List<Map<String,Object>> methods=new ArrayList<>();
        for(TypeDeclaration<?> type:unit.findAll(TypeDeclaration.class)) {
            String owner=qualified(type,pkg);
            declared.add(type.getNameAsString());declared.add(owner);types.add(owner);
            if(type instanceof ClassOrInterfaceDeclaration c) {
                c.getExtendedTypes().forEach(p->{parents.add(p.getNameAsString());parents.add(p.asString());});
                c.getImplementedTypes().forEach(p->{parents.add(p.getNameAsString());parents.add(p.asString());});
            }
            for(BodyDeclaration<?> member:type.getMembers()) {
                if(member instanceof FieldDeclaration field)for(VariableDeclarator v:field.getVariables()){declared.add(v.getNameAsString());declared.add(owner+"."+v.getNameAsString());}
                if(member instanceof MethodDeclaration m) {
                    declared.add(m.getNameAsString());declared.add(owner+"."+m.getNameAsString());

                }
            }
        }
        List<Map<String,Object>> unusedTypes=new ArrayList<>();
        for(TypeDeclaration<?> type:unit.getTypes()) SourceFingerprints.collect(type,pkg+type.getNameAsString(),methods,unusedTypes);
        // Member additions must not poison every method in the declaring file.
        SortedMap<String,Object> semanticTypes=new TreeMap<>();
        for(TypeDeclaration<?> type:unit.findAll(TypeDeclaration.class)) {
            TypeDeclaration<?> header=type.clone(); header.getMembers().clear();
            if(header instanceof EnumDeclaration e) e.getEntries().clear();
            TypeDeclaration<?> schema=type.clone();
            schema.getMembers().removeIf(m->m instanceof MethodDeclaration || m instanceof ConstructorDeclaration
                    || m instanceof InitializerDeclaration || m instanceof TypeDeclaration<?>);
            SortedMap<String,Object> fields=new TreeMap<>();
            for(BodyDeclaration<?> member:type.getMembers()) if(member instanceof FieldDeclaration field)
                for(VariableDeclarator variable:field.getVariables()) {
                    FieldDeclaration isolated=field.clone();isolated.getVariables().clear();isolated.addVariable(variable.clone());
                    fields.put(variable.getNameAsString(),object("sha256",SourceFingerprints.hash(isolated),"usedNames",names(isolated)));
                }
            if(type instanceof EnumDeclaration e) for(EnumConstantDeclaration item:e.getEntries())
                fields.put(item.getNameAsString(),object("sha256",SourceFingerprints.hash(item),"usedNames",names(item)));
            semanticTypes.put(qualified(type,pkg),object("headerSha256",SourceFingerprints.hash(header),
                    "schemaSha256",SourceFingerprints.hash(schema),"headerNames",names(header),
                    "schemaNames",names(schema),"fields",fields));
        }
        for(Map<String,Object> method:methods) for(MethodDeclaration declaration:unit.findAll(MethodDeclaration.class)) {
            if(declaration.getBegin().orElseThrow().line==(Integer)method.get("startLine")
                    && declaration.getNameAsString().equals(method.get("methodName"))
                    && AnonymousIdentity.parameterTypes(declaration).equals(method.get("parameterTypes"))
                    && declaration.findAncestor(TypeDeclaration.class).map(t->qualified(t,pkg)).orElse("").equals(method.get("className"))) {
                method.put("usedNames",names(declaration)); break;
            }
        }
        CompilationUnit importUnit=new CompilationUnit();
        unit.getImports().forEach(i->importUnit.addImport(i.clone()));
        boolean complex=unit.findAll(ObjectCreationExpr.class).stream().anyMatch(c->c.getAnonymousClassBody().isPresent())
                || !unit.findAll(com.github.javaparser.ast.stmt.LocalClassDeclarationStmt.class).isEmpty();
        return object("supported",true,"apiSha256",SourceFingerprints.hash(api),
                "importsSha256",SourceFingerprints.hash(importUnit),
                "usedNames",new ArrayList<>(used),"declaredNames",new ArrayList<>(declared),"types",new ArrayList<>(types),
                "parents",new ArrayList<>(parents),"methods",methods,"cacheable",!complex,
                "semanticTypes",semanticTypes,"importNames",unit.getImports().stream().map(i->i.getNameAsString()+(i.isAsterisk()?".*":"")).sorted().toList());
    }
    private static List<String> names(Node node) {
        SortedSet<String> names=new TreeSet<>();
        node.findAll(SimpleName.class).forEach(n->names.add(n.asString()));
        node.findAll(Name.class).forEach(n->{names.add(n.asString());names.add(n.getIdentifier());});
        node.findAll(com.github.javaparser.ast.type.ClassOrInterfaceType.class).forEach(n->names.add(n.asString()));
        return new ArrayList<>(names);
    }
    private static String qualified(TypeDeclaration<?> type,String pkg) {
        List<String> names=new ArrayList<>();Node current=type;
        while(current instanceof TypeDeclaration<?> t){names.add(t.getNameAsString());current=t.getParentNode().orElse(null);}
        Collections.reverse(names);return pkg+String.join(".",names);
    }
}
