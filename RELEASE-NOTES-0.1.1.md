# dsh-traqen v0.1.1

## 更新内容

- 改善 Windows 路径、Git 信任边界与私有缓存权限兼容性。
- 修复工程切换期间进度文件受占用导致的解析失败，并提供脱敏错误原因。
- 修复显式 record accessor 的调用关系归一化。
- 支持 MyBatis-Plus 新旧 service 包名的静态建模。
- 增加 XML Mapper 与控制器父类型的项目级分析边界提示。
- 统一进度页与侧栏的未归类入口统计口径。

## 验证

九个项目的三方对照已通过：节点、边、表访问、HTTP、诊断及 nodes/edges SHA 一致。newbee-mall 的完整分析与功能树人工复验通过，74/74；未归类入口与侧栏均为 1，XML 与控制器父类型提示可见。

[完整 Windows 双矩阵 CI](https://github.com/qianfengXY/dsh-traqen-ci/actions/runs/48505703140) 已通过。

## 已知问题

- `CONTROLLER_PARENT_UNRESOLVED` 可能误报非路由 Spring 接口，已知实例包括 newbee-mall 的 `ErrorViewResolver` 和 RuoYi 的 `DisposableBean`。本版暂不修复；该提示不能单独证明 HTTP 路由缺失。
- 纯 XML Mapper 的 SQL 暂不解析，相关表关系可能缺失。XML 提示只说明静态分析边界，不表示已解析 SQL 正文。
- litemall 生成页面体积较大，约 26.8 MB；本版仅记录，未优化体积。
- 实体缺少可解析的 `@TableName` 时，会报告 `TABLE_NAME_UNRESOLVED`，对应表关系不建立。

## 下载校验

发布附件：`dsh-traqen-0.1.1.tgz`

SHA256：`4a84e8ceec6d7209c24cf2a1f7e5433667838da8644dff7c8e52d688691576ed`

包内 JAR SHA256：`f3ad5967b324ae1a084a3fe43897583a3375d4351b8aa42a3cfa6e016ddb49f0`
