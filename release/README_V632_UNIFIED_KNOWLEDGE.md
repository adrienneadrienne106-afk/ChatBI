# V6.3.2 统一指标知识获取

版本 `main-agent-unified-rag-1`。基于 V6.3.1 累计补丁，仅改主Agent、NL2SQL知识获取接口、实验室设置和评测；原始数据、数据库配置、历史SQLite、Embedding索引不包含在补丁中。不修改旧工作台。

## 架构

- 现有前置候选检索和 `search_metrics` 仍由同一检索模块提供。默认工作台为 adaptive；Python构造函数保留 full 上下文默认以兼容旧脚本。
- 已确定标准指标走原编译器或精确知识读取；复杂 `query_flexible` 新增可选 `knowledge_ids`（合法指标ID数组，最多25项，去重）。模型提示要求提供相关ID，不等同于SQL输出指标。它与后端 `focus` 完全分离：`focus` 才是标准输出约束。未选/空数组保守回退完整25项定义，不再重新运行BM25/BGE/RRF；保留旧工具参数兼容。未知或非法ID拒绝，在SQL执行前返回错误。
- 详细知识读取按ID + 原有依赖图BFS闭包，保留完整schema、tables、fields、relationships、data_quality；已有最多3条按指标ID选择的参考SQL。不会因知识选择而改变SQL安全、语义校验、时间范围、风险复核或允许的输出列。原有指标别名业务口径检查仍保留，不是第二次向量搜索。
- `query_trace[].knowledge_route`：`agent_selected_ids`、`standard_metric_id`、`full_fallback`、`legacy_backend`；实际 `retrieval` 记录注入指标；精确复杂查询附 `selection_role=knowledge_only_not_output_focus`。
- 旧二次混合检索、别名、全量三个模式仍可作为对照，不是默认业务路径。已有V6.3.1会话兼容。

## 安装与验证

关闭 Streamlit，把累计zip直接解压覆盖 D:\projects\ChatBI。保留原 `.env`、数据与 `models/chatbi_embedding/`。

```powershell
cd D:\projects\ChatBI
python -B -X utf8 evaluation/test_unified_knowledge.py
python -B -X utf8 evaluation/test_agent_context.py
python -m streamlit run app_agent_lab.py --server.port 8507
```

工作台选择「主Agent指标上下文：自适应候选＋自主检索」「SQL详细知识获取：统一知识获取」。开启新会话试问「2018年第二季度，只看SP州，按同一期间分别给出商品销售额和客单价，并比较各商品品类的销售贡献」；具体工具路径由模型选择，不保证一定调用 flexible；若希望强制检验复杂后端，请运行下面固定子问题回放。

```powershell
python -B -X utf8 evaluation/run_unified_knowledge_eval.py --live --variant both --limit 4 --require-dense
```

固定相同子问题与已知指标ID，旧二次RAG和按ID获取各执行4题（最多6题）。对比真实NL2SQL输入/输出/缓存Token、结果与既有独立CSV参考值匹配、注入指标数和耗时。该实验**不测试主Agent选择ID的准确率**，也不等于端到端Token节省。输出 `evaluation/runs/unified_knowledge_*/summary.json` 和 `turns.jsonl`。

如继续做全量/Top5/自适应三组主Agent对照，统一使用同一后端：

```powershell
python -B -X utf8 evaluation/run_agent_context_eval.py --live --variant all --limit 6 --require-dense
```

可通过 `--backend-mode hybrid` 单独复现之前的后端配置，但不要混合不同后端比较前置上下文策略。

## 本轮验证边界

24项新增检查、8个已有回归脚本成功退出。六条后端评测题参考值存在，比较函数对正确fixture及篡改数值的结果符合预期。本环境缺少SQLGlot、DeepSeek、MySQL、Streamlit、预训练Embedding，模型、数据库及SQL安全校验的集成测试使用mock；真实AST部分明确跳过。真实API/数据库/界面尚未验证。

离线选择例：6条固定复杂子问题，已知ID人工指定，旧混合模式因缺少索引降级BM25，平均注入6.67项；按ID加依赖平均3项。此对照不是实际RRF，也不是Token测量，不能作为真实端到端收益。精确知识可能遗漏模型未声明的相关指标；空数组全量回退会增加上下文，且增加的tool参数也有成本。保留全量schema是为了不牺牲字段和关联规则。依赖图是业务相关性边，不是数学恒等式。
