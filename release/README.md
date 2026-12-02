# ChatBI 版本与实验索引

[返回项目首页](../README.md) · [当前部署指南](../docs/deployment.md)

这一目录保存各阶段的设计、实验和补丁说明。阅读当前实现可从 V6.5.4 往前追溯；复现旧实验时，应使用对应版本的数据、依赖和评测口径。旧文档内的命令以当时的项目根目录为工作目录。

| 阶段 | 阅读入口 |
| --- | --- |
| V2–V4 · 从问数到经营看板 | [V2 网页版](README_V2.md) · [V2 评测](README_EVAL.md) · [V3](README_V3.md) · [V3.1 修复](README_V31.md) · [V4 经营分析](README_V4.md) |
| V5–V6.0 · 综合诊断与多轮对话 | [V5](README_V5.md) · [V5.1](README_V51.md) · [V6.0](README_V6.md) · [维护补丁](README_V602.md) · [洞察报告](README_V603.md) · [V6.0.4](README_V604.md) · [V6.0.6](README_V606.md) |
| V6.0.6 · 查询范围和跨期路由 | [范围修复 2](README_V606_SCOPE2.md) · [范围修复 4](README_V606_SCOPE4.md) · [展示与取数](README_V606_SCOPE5.md) · [跨期比较](README_V606_LOOKUP_ROUTE.md) |
| V6.1.1 · 问题规格与追问 | [主 Agent 实验入口](README_MAIN_AGENT_LAB.md) · [查询规格](README_V611.md) · [规格修订](README_V611_QUERY_SPEC2.md) · [语义对话](README_V611_SEMANTIC_DIALOGUE.md) · [意图契约](README_V611_INTENT_CONTRACT.md) · [跨年处理](README_V611_CROSS_YEAR.md) |
| V6.1.2–V6.2 · SQL 与执行风险 | [指标编译器](README_V612_COMPILER.md) · [期间契约](README_V612_PERIOD_CONTRACT.md) · [SQL 语义](README_V613_SQL_SEMANTICS.md) · [风险感知执行](README_V614_RISK.md) · [请求风险](README_V62_REQUEST_RISK.md) · [配送分析](README_V62_DELIVERY_ANALYSIS.md) · [累计补丁](README_V62_CUMULATIVE.md) |
| V6.3 · 混合检索与上下文 | [混合 RAG 与本地向量索引](README_V63_HYBRID_RAG.md) · [指标上下文](README_V631_AGENT_CONTEXT.md) · [统一知识获取](README_V632_UNIFIED_KNOWLEDGE.md) |
| V6.4 · 证据与时间粒度 | [编译覆盖与证据对齐](README_V640_COMPILER_EXPANSION.md) · [Fact Bank](README_V641_FACT_BANK.md) · [时间粒度契约](README_V642_PERIOD_CONTRACT.md) |
| V6.5.0–V6.5.2 · 从事实生成报告 | [结论核验](README_V650_CONCLUSION.md) · [回答契约](README_V651_ANSWER_CONTRACT.md) · [Fact-ID 报告](README_V652_FACT_REPORT.md) |
| V6.5.3–V6.5.4 · 工作台与引擎 | [历史 Streamlit 预览](README_ENTERPRISE_PREVIEW.md) · [企业工作台](README_V653.md) · [当前业务引擎](README_V654.md) |
| V6.6 · 冻结评估方案 | [评估方案原文](../README_V660_FINAL_EVAL.md)的路径已登记在[冻结清单](../evaluation/benchmark/final_freeze_reference.json)中，原文保留在仓库根目录。 |
