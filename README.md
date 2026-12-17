# 按图寻源 · dsh-traqen

DSH 插件：把已提交的 Java 工程组织成 **业务功能 → 接口 → 代码 → 数据 → 测试证据链图谱**。提供源码依据、静态调用与读写关系、测试关联、功能说明和分析进度/运行记录。

这是独立的插件源码仓库，不含示例业务工程、内部任务/验收记录、真实模型响应、工作区缓存或截图。公开包不携带内部项目专用前缀/任务规则；规则为空时只使用分析器能够从源码证明的能力。

## 运行与构建要求

- DSH：`>=0.2.2-rc.3 <0.2.3-0`。
- Node.js：`>=24.9.0`；Python：`>=3.10`；Git；Java：**17 或更高版本**。
- 从源码构建另需 Maven **3.9+**。首次 Maven 构建需获取公共依赖；无需 npm 依赖安装。
- DSH 启动环境须能找到 Python 3.10+（Windows 优先 `py -3`）、`git`、`java`，或为 Java 设置 `JAVA_HOME`。

## Windows

- Windows 暂不自动清理旧构建，以免误删仍在读取的结果。缓存占用会随构建次数增加。
- 安装 Git for Windows、Python **3.10+**（建议安装 `py` 启动器）和 JDK **17+**，确保 DSH 的启动环境 PATH 可找到工具。可在终端检查 `git --version`、`py -3 --version`、`java -version`；插件不会修改系统 PATH 或重启 DSH。
- Windows 按 `py -3` → `python` → `python3` 探测，并实际检查版本；商店占位程序和过旧解释器不算成功。`JAVA_HOME` 使用 `bin/java.exe`，支持带空格的路径。POSIX 保留现有解释器优先级。
- Git 的空设备在 Windows 为 `NUL`，POSIX 为 `/dev/null`；仍隔离系统／全局 Git 配置、禁用 hooks/fsmonitor、网络与 lazy fetch。**仅对用户明确选择／此前绑定的仓库根，给本次只读命令传 `-c safe.directory=<根路径>`**，不修改全局配置，不使用 `*`。后续导出仍借用对象库，在插件自有 bare 上下文禁用 filters／attributes，不执行语料脚本。Git 失败显示脱敏后的 stderr 首行；配置取值、URL 与认证内容不显示。
- 本机路径仅在 Windows 按规范化分隔符与不区分大小写比较；图谱 ID、Git 文件路径和源码行号保持原值。CRLF 不改写。Windows 不可用名称、反斜杠／盘符逃逸及大小写冲突的归档会拒绝，不合并或覆盖源码。
- 「选择工程文件夹」复用 DSH 官方 `workspace.picker`（列出已有工作区，宿主提供目录选择时也能添加）。菜单锚定实际点击按钮；无工厂、空工厂、工厂异常或失效工作区均有可见提示，可改填绝对路径再绑定。打开选择器／绑定本身不启动分析。
- Windows 取消使用 `taskkill /PID <本任务子进程> /T /F`，不按程序名批量终止、不调用 shell；POSIX 仍终止自有进程组。取消及权限行为依赖操作系统，安装后应在目标 Windows/DSH 环境核对；Windows ACL 不等同于 POSIX `0600` 权限。

## 从源码构建、测试和打包

在这个仓库的根目录执行：

```sh
node --version
python3 --version
java -version
mvn --version
npm run build
npm test
npm run pack
```

`build` 从本仓库的 Java 源码编译并测试分析器，生成含依赖的 JAR，再将**本仓库同一份 viewer**、文档依据解析器和增量计算代码准备到 `plugins/dsh-yuanwei/runtime/`。它不会读取任何 DSH profile、安装插件、打开工作区、调用模型或执行被分析工程的构建脚本。

`test` 运行插件单元测试；其中模型、DSH 环境和工程均为自建夹具/内存 mock，不连接真实模型或业务工程。构建生成的 `runtime/`、测试临时文件与发布包均不进入 Git。

`pack` 校验准备好的运行时，生成 **`dist/dsh-traqen-0.1.5.tgz`** 和 SHA-256。包内插件的兼容名称仍为 `dsh-yuanwei`，以保持既有模块与资源标识一致；GitHub 仓库与发布归档名为 `dsh-traqen`。

需要重复构建时，重新执行上述命令即可。Maven 的标准 `MAVEN_ARGS` 可用于指定离线缓存/公共镜像；不要将私有仓库凭据写进本仓库。发布包带预构建运行时，安装者不需要 Maven。

## 在 DSH 中通过本地路径安装

### 安装发布包

1. 将 `dsh-traqen-0.1.5.tgz` 解压到准备长期保留的目录；例如：
   ```sh
   mkdir -p /path/to/traqen-plugin
   tar -xzf /path/to/dsh-traqen-0.1.5.tgz -C /path/to/traqen-plugin
   ```
2. 在 DSH 的 **插件 → 添加插件 → 本地路径**，选择解压后的 **`/path/to/traqen-plugin/package`**（含插件清单的目录）。仅通过 DSH 官方安装界面操作，不手改 profile。
3. 按 DSH 提示启用“按图寻源”。若已经安装旧的本地开发版本，先在插件界面停用旧行，避免重复注册。

### 安装源码构建结果

完成 `npm run build` 后，本地路径选择 **`/path/to/dsh-traqen/plugins/dsh-yuanwei`**，而不是源码仓库根目录。根目录清单只提供构建命令；实际 DSH 插件清单在上述子目录。

## 使用与模型调用

- 打开/切换工作区只读已有结果，**不会自动开始第一次分析**。首次须人工点“开始分析”；模型生成前显示确认，取消生成功能树则只构建代码图。
- 顶栏主按钮与菜单提供增量分析/全量重新分析，进度图标打开总览、当前分析、分析记录、单次结果统计。
- 手动增量先确认受影响范围、预计调用及模型；默认更新受影响的功能说明，取消勾选则只更新代码图并保留“待更新”。没有待更新功能时不调用模型。
- **自动增量更新默认关闭，只能在设置里更改。** 开启即授权已分析工作区后续新提交自动更新代码图和受影响说明（可能消耗模型用量），不再为每次自动更新弹框；未分析工程仍不会自动分析。
- 功能树生成和说明更新使用 **DSH 已配置/选定的模型**；插件不携带密钥，不单独配置模型服务，也不会因为打开页面而调用模型。实际费用由 DSH 的模型服务决定，预估不是账单。
- 模型输出经程序核对；失败保留代码图与原说明/待更新标记，重试有界。生成内容仍需人工复核，不能把通过结构核对等同业务语义正确。
- 数据默认保存在用户目录下插件专用缓存中。运行记录仅保留元数据；单次模型失败诊断可能在私有缓存保存可见响应，**不要将工作区缓存作为公开附件**。

## v0.1.1 的工程范围与分析改进

- Git 仓库下只有一个浅层、已提交的 Java 构建子工程时可自动定位；有多个候选时必须明确选择。根构建文件保留整个多模块范围；不执行工程构建脚本。图谱锚点保留 Git 相对路径，工程外的兄弟目录不会混入文档或功能核对。
- 扩展 Mapper 的泛型参数、官方批量读写契约、Java 21 switch 模式及中文去重诊断使用当前分析器实现；自定义重名方法与无法证明的关系不补造读写边。
- Windows 私有缓存写入前应用并核对原生 DACL，只允许本地用户、SYSTEM 与 Administrators；不以 POSIX 模式位冒充 NTFS 权限，拒绝额外读取 ACE 与链接。

## 已知局限与隐私边界

- 仅 Java/Spring 静态分析，支持常见 Spring MVC、Repository/JPA 与测试源码关联；不运行被分析工程。
- 支持 MyBatis-Plus（BaseMapper / IService / ServiceImpl / `@TableName`）与 `@Select` 等 Java 注解 SQL；**纯 XML Mapper 的 SQL 暂不解析，表关系会缺失**。
- v0.1.1 增加 MyBatis-Plus `IService<T>` / `ServiceImpl<M,T>` 的有限源码先验：只为能证明实体及表的终结操作建立读写关系；链式 builder 工厂不算 I/O。缺失祖先不会连带屏蔽本类可精确证明的私有方法、注入字段调用。套件更新为 1.23.2，未解析调用使用完整表达式卡片；无功能树自动回退到接口图。
- 反射、动态分派、运行时配置、隐式级联/事务行为等可能无法证明，不补造关系。自定义框架前缀/任务入口需要显式可核对规则，本包不附内部项目规则。
- 测试线表示源码中的直接/间接关联，**不是运行时覆盖率**。
- 生成说明仅发送有界的源码/签名与依据片段；不承诺能识别业务代码中所有形式的秘密。使用前应确认组织允许相关源码发送给所选模型。
- 当前版本面向本地拥有者工作区；不将接口作为公开远程分析服务。

## 许可证

自有源码采用 MIT，见 `LICENSE`。预构建 JAR 中的第三方组件仍遵循各自许可证，清单及原始声明见 `THIRD_PARTY_NOTICES.md` 和 `third_party_licenses/`。`viewer/design_kit/` 与源码中的同一份设计套件保持一致。

## English

Traqen is a DSH plugin that connects Java business features, endpoints, methods, data access and static test evidence. It uses source-only analysis and optional, explicitly authorized DSH model calls for feature descriptions. Requires DSH `>=0.2.2-rc.3 <0.2.3-0`, Node `>=24.9.0`, Python 3.10+, Git and Java 17+. Build with `npm run build`, test with `npm test`, and package with `npm run pack`. Install the extracted plugin directory through DSH's official local-path plugin installer. First-time analysis is never started just by opening a workspace. MIT for project-owned code; bundled dependencies retain their upstream licenses.

## 未识别到入口时：配置 source-rules.json

若非测试入口为零，代码图仍可用；功能树生成、重新生成和更新会以 `NO_ENTRYPOINTS` 停止，预计和实际模型调用均为 0，已有树保留。先检查提交中的生产源码和扫描范围，不要通过修改提示词重试。

插件读取**插件目录**（源码中为 `plugins/dsh-yuanwei/`）下的 `source-rules.json`，不是被分析项目的同名文件。默认 `{"rules":[],"jobRules":[]}`。复制同目录的 `source-rules.example.json` 内容，按实际源码改写并保存到前者（UTF-8 JSON，最多 65536 字节），再重新分析代码图。示例文件不会自动加载。至少一个 `rules` 或 `jobRules` 非空才传给 Java 分析器。

```json
{
  "rules": [{
    "id": "demo.api", "description": "Demo web routes",
    "prefix": "/api", "annotation": "demo.Web", "packagePattern": "demo.web.**",
    "basis": [{"file": "src/main/java/demo/Web.java", "startLine": 2, "endLine": 3,
               "snippet": "@org.springframework.web.bind.annotation.RestController\npublic @interface Web { String PREFIX = \"/api\"; }"}],
    "overrideKeys": [], "configFiles": []
  }],
  "jobRules": [{
    "id": "demo.job", "description": "Demo worker",
    "handlerInterface": "demo.Task", "componentAnnotation": "demo.Worker",
    "entryMethod": "run", "paramTypes": [], "beanNameRule": "lowercase_first_character",
    "basis": [{"file": "src/main/java/demo/Task.java", "startLine": 2, "endLine": 2,
               "snippet": "public interface Task { void run(); }"}]
  }]
}
```

- 顶层 `rules` 必填，`jobRules` 可选，均为数组。不要加未知字段。每条规则的 `id` 全局唯一（英文字母或数字开头，其后还可用 `._-`），`description` 为非空说明。`basis` 为非空证据数组；每项 `file` 是项目相对路径（用 `/`，仅生产 `src/main/java` 下的普通 Java 源文件），`startLine`、`endLine` 是从 1 开始的闭区间，范围中必须含原文 `snippet`。逐项核对已提交快照；缺失、越界或片段不符不能证明规则。请提供真实路由注册或调度契约的依据，片段存在不等于运行时行为已经验证。
- HTTP：`annotation` 是类注解全限定名，`packagePattern` 匹配控制器所在包，区分大小写、按点分段，`*`、`?` 匹配段内任意串、单字符，整段 `**` 匹配零到多段。`prefix` 是以 `/` 开头、无空白和占位符的字面路径，拼到已声明映射之前。多规则命中不猜优先级。`overrideKeys` 是可能改写前缀的点分配置键数组，`configFiles` 是待查的相对配置路径数组；发现覆盖、无法安全解析或读不到时不能确认前缀。插件快照不导出配置文件，仅在确无这类依赖时两者填 `[]`。
- 示例要求 `demo.Web` 在证据文件中唯一声明为顶层注解并直接标注 Spring `@RestController` 或 `@Controller`，元注解和使用处均用全限定名或明确单类型导入。`demo.web` 包中 `@demo.Web` 类的方法若标注 Spring `@GetMapping("/ping")`，得到 `/api/ping`。仍需标准 Spring 方法映射；不推测任意私有路由注解、类名或包名。
- 任务：具体类须实现 `handlerInterface`（接口全限定名），有 `componentAnnotation`（组件注解全限定名）或源码可证的元注解。`entryMethod` 是方法名，`paramTypes` 按声明顺序列擦除后的类型（引用类型写全名，无参用 `[]`），须能唯一定位公开非静态实现及源码方法体。`beanNameRule` 只支持 `lowercase_first_character`（默认类名首字母小写）。例如在 `demo` 包声明 `public @interface Worker {}`，再写 `@Worker public class Sync implements Task { public void run() {} }`，对应 `sync`。
- 分析器还接受可选数组 `callbackRules`：同样的 `id`、`description`、`basis`，以及 `interfaceType`（接口全名）、`method`（方法名）、`paramTypes`（同上）、`trigger`（触发标识，匹配 `[a-z][a-z0-9_]*`）。仅配置此数组不会触发插件传参。
