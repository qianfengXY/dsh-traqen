# Third-party notices

项目自有源码采用 MIT。运行包中的 Java 分析器使用下列第三方组件；这些组件保留各自许可证，不因本仓库 LICENSE 变为 MIT。

清单结合 shaded JAR 元数据、Maven 依赖声明与实际类文件核对；Checker Qual 的 JAR 不带 Maven pom.properties，因此额外核对了嵌入类的字节一致性。未内嵌 Node.js、Python、JDK 或 DSH。JUnit 与 JSON Schema Validator 仅用于开发测试，不进入运行 JAR。

| Component | Version | Selected license | Upstream / license evidence |
|---|---|---|---|
| org.yaml:snakeyaml | 2.5 | Apache-2.0 | https://repo.maven.apache.org/maven2/org/yaml/snakeyaml/2.5/ ; `third_party_licenses/Apache-2.0.txt`; upstream POM license declaration |
| com.github.javaparser:javaparser-core | 3.26.3 | Apache-2.0 | https://repo.maven.apache.org/maven2/com/github/javaparser/javaparser-core/3.26.3/ ; `third_party_licenses/Apache-2.0.txt`; upstream POM license declaration |
| com.github.javaparser:javaparser-symbol-solver-core | 3.26.3 | Apache-2.0 | https://repo.maven.apache.org/maven2/com/github/javaparser/javaparser-symbol-solver-core/3.26.3/ ; `third_party_licenses/Apache-2.0.txt`; upstream POM license declaration |
| org.javassist:javassist | 3.30.2-GA | Apache-2.0 | https://repo.maven.apache.org/maven2/org/javassist/javassist/3.30.2-GA/ ; `third_party_licenses/Apache-2.0.txt`; upstream POM license declaration |
| com.google.guava:guava | 33.3.1-jre | Apache-2.0 | https://repo.maven.apache.org/maven2/com/google/guava/guava/33.3.1-jre/ ; `third_party_licenses/guava/META-INF__LICENSE` |
| com.google.guava:failureaccess | 1.0.2 | Apache-2.0 | https://repo.maven.apache.org/maven2/com/google/guava/failureaccess/1.0.2/ ; `third_party_licenses/Apache-2.0.txt`; upstream POM license declaration |
| com.google.guava:listenablefuture | 9999.0-empty-to-avoid-conflict-with-guava | Apache-2.0 | https://repo.maven.apache.org/maven2/com/google/guava/listenablefuture/9999.0-empty-to-avoid-conflict-with-guava/ ; `third_party_licenses/Apache-2.0.txt`; upstream POM license declaration |
| com.google.code.findbugs:jsr305 | 3.0.2 | Apache-2.0 | https://repo.maven.apache.org/maven2/com/google/code/findbugs/jsr305/3.0.2/ ; `third_party_licenses/Apache-2.0.txt`; upstream POM license declaration |
| com.google.errorprone:error_prone_annotations | 2.28.0 | Apache-2.0 | https://repo.maven.apache.org/maven2/com/google/errorprone/error_prone_annotations/2.28.0/ ; `third_party_licenses/Apache-2.0.txt`; upstream POM license declaration |
| com.google.j2objc:j2objc-annotations | 3.0.0 | Apache-2.0 | https://repo.maven.apache.org/maven2/com/google/j2objc/j2objc-annotations/3.0.0/ ; `third_party_licenses/Apache-2.0.txt`; upstream POM license declaration |
| com.fasterxml.jackson.core:jackson-databind | 2.21.4 | Apache-2.0 | https://repo.maven.apache.org/maven2/com/fasterxml/jackson/core/jackson-databind/2.21.4/ ; `third_party_licenses/jackson-databind/META-INF__LICENSE`, `third_party_licenses/jackson-databind/META-INF__NOTICE` |
| com.fasterxml.jackson.core:jackson-annotations | 2.21 | Apache-2.0 | https://repo.maven.apache.org/maven2/com/fasterxml/jackson/core/jackson-annotations/2.21/ ; `third_party_licenses/jackson-annotations/META-INF__LICENSE`, `third_party_licenses/jackson-annotations/META-INF__NOTICE` |
| com.fasterxml.jackson.core:jackson-core | 2.21.4 | Apache-2.0 | https://repo.maven.apache.org/maven2/com/fasterxml/jackson/core/jackson-core/2.21.4/ ; `third_party_licenses/jackson-core/META-INF__FastDoubleParser-LICENSE`, `third_party_licenses/jackson-core/META-INF__FastDoubleParser-ThirdParty-LICENSE`, `third_party_licenses/jackson-core/META-INF__LICENSE`, `third_party_licenses/jackson-core/META-INF__Schubfach-LICENSE`, `third_party_licenses/jackson-core/META-INF__NOTICE` |
| org.checkerframework:checker-qual | 3.43.0 | MIT | https://repo.maven.apache.org/maven2/org/checkerframework/checker-qual/3.43.0/ ; `third_party_licenses/checker-qual/META-INF__LICENSE.txt` |

## Retained notices and alternative licenses

- `third_party_licenses/` preserves the original LICENSE/NOTICE/COPYING files available in each input artifact, including copyright notices; no local dependency POM or machine configuration is redistributed. Apache-2.0 components without an embedded text use the complete Apache-2.0 license retained from Guava.
- JavaParser offers LGPL/Apache dual licensing; this distribution elects **Apache-2.0**. Javassist offers MPL/LGPL/Apache alternatives; this distribution elects **Apache-2.0**.
- Jackson Core additionally embeds FastDoubleParser and Schubfach code. Their own license and third-party license texts are retained verbatim in `third_party_licenses/jackson-core/`; their MIT/other upstream terms apply to those portions. These notices are not replaced by the Jackson Apache license.
- Checker Qual is MIT; its original MIT text and copyright notice are retained at `third_party_licenses/checker-qual/META-INF__LICENSE.txt`.
- `viewer/design_kit/` is the project-owned Traqen design kit, kept byte-for-byte from the source. It is not an external npm package; project-owned licensing applies.
- Future dependency changes must update this inventory and retain any additional upstream notices.

## Dependency sources

Versioned upstream Maven artifacts are linked above. License declarations were read from those artifacts' public POM metadata (not user settings); the runtime contains their compiled classes only. Source may be obtained from the corresponding upstream project/source artifact. No business-project source, test corpus, model response, DSH profile, credential, screenshot or internal review report is included.
