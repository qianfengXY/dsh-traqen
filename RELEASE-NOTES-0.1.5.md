# 按图寻源 0.1.5 · 零入口诊断与入口规则说明

修复 [issue #2](https://github.com/qianfengXY/dsh-traqen/issues/2) 第 1–3 条：

- 全量生成、重新生成、增量更新在没有非测试入口或分组时以 `NO_ENTRYPOINTS` 停止，不调用模型或尝试修复。代码图可用，原功能树保留。
- 已确认入口为零时，预览显示原因和预计调用 0 次，禁用该次功能树确认。尚未解析不等于零。
- README 说明 `source-rules.json` 字段、证据和匹配方式。随包附 `source-rules.example.json`，不自动启用。示例覆盖有直接 Spring 控制器元注解及源码证据的自定义注解、路径前缀和任务接口；不代表支持任意内部框架。

第 4 条未做：不按类名或包名猜测入口。

## 验证范围

macOS：Maven 749、Node 804 通过，Python 329 项中 5 项跳过，其余通过；安装包解至临时目录冷跑一次并验证 AI 准备。Windows CI（Node 24.x、LTS）两组均通过：每组 Maven 724、Node 802（跳过 6）、插件 Python 332（跳过 5）；源码与安装包各三轮冒烟，含 AI 准备。未调用真实模型，未在报告者的私有工程上验证。
