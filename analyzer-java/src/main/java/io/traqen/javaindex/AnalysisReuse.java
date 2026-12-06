package io.traqen.javaindex;

import com.fasterxml.jackson.databind.*;
import com.fasterxml.jackson.core.type.TypeReference;
import java.io.IOException;
import java.nio.file.*;
import java.util.*;

/** Opt-in, pre-enrichment graph checkpoints. Never alters the ordinary full-analysis path. */
final class AnalysisReuse {
    private static final ObjectMapper JSON=new ObjectMapper().enable(DeserializationFeature.FAIL_ON_TRAILING_TOKENS);
    private static final ThreadLocal<AnalysisReuse> CURRENT=new ThreadLocal<>();
    private final Set<String> files;
    private final Map<String,Object> previous;
    private final Map<String,Object> captured=new LinkedHashMap<>();
    private final Path output;
    private AnalysisReuse(Set<String> files,Map<String,Object> previous,Path output){this.files=files;this.previous=previous;this.output=output;}
    static void begin(Path input,Path list,Path output)throws IOException {
        Map<String,Object> previous=Map.of();Set<String> files=new TreeSet<>();
        if(input!=null) {
            previous=JSON.readValue(Files.readString(input),new TypeReference<>(){});
            if(!Objects.equals(previous.get("version"),1))throw new IOException("Unsupported analysis checkpoint");
            List<String> selected=JSON.readValue(Files.readString(list),new TypeReference<>(){});
            for(String file:selected) {
                if(!file.matches("(?:[^/]+/)*src/(?:main|test)/java/.+\\.java")||file.contains("\\")||Arrays.asList(file.split("/")).contains(".."))throw new IOException("Unsafe reuse filename");
                files.add(file);
            }
        }
        CURRENT.set(new AnalysisReuse(files,previous,output));
    }
    static boolean reused(String file){AnalysisReuse c=CURRENT.get();return c!=null&&c.files.contains(file);}
    @SuppressWarnings("unchecked")
    static List<Map<String,Object>> records(String stage,String kind) {
        AnalysisReuse c=CURRENT.get();if(c==null)return List.of();
        Object value=c.previous.get(stage);if(!(value instanceof Map<?,?> document))return List.of();
        Object records=document.get(kind);if(!(records instanceof List<?> list))return List.of();
        List<Map<String,Object>> result=new ArrayList<>();
        for(Object record:list)if(record instanceof Map<?,?> map) {
            Set<String> citations=new HashSet<>();files(record,citations);
            if(!citations.isEmpty()&&c.files.containsAll(citations))result.add((Map<String,Object>)map);
        }
        return result;
    }
    private static void files(Object value,Set<String> result) {
        if(value instanceof Map<?,?> map) {
            if(map.get("file") instanceof String file&&map.containsKey("startLine"))result.add(file);
            for(Object child:map.values())files(child,result);
        } else if(value instanceof List<?> list)for(Object child:list)files(child,result);
    }
    static void capture(String stage,Map<String,Object> document)throws IOException {
        AnalysisReuse c=CURRENT.get();if(c==null)return;
        // Deep snapshot before the global post-passes mutate symbols/diagnostics.
        Map<String,Object> raw=new LinkedHashMap<>();
        for(String kind:List.of("nodes","edges","diagnostics"))raw.put(kind,document.get(kind));
        c.captured.put(stage,JSON.readValue(JSON.writeValueAsBytes(raw),new TypeReference<Map<String,Object>>(){}));
    }
    static void finish()throws IOException {
        AnalysisReuse c=CURRENT.get();CURRENT.remove();if(c==null)return;
        if(c.output!=null){c.captured.put("version",1);Main.writeAtomically(c.output,IndexDocument.bytes(c.captured));}
    }
    static void clear(){CURRENT.remove();}
}
