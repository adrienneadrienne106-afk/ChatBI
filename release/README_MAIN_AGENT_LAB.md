# ChatBI 主 Agent 实验分支 · main-agent-lab-1

## 安装与启动
基于 V6.1.1 semantic-dialogue-3 项目。仅新增文件，不替换 app_v6.py 或现有源码，不覆盖历史数据。解压至项目根目录，关闭或保留原工作台均可。

```powershell
cd D:\projects\ChatBI
python -B -X utf8 evaluation/test_main_agent_lab.py
python -m streamlit run app_agent_lab.py --server.port 8507
```
打开 http://localhost:8507 。旧工作台仍用 8506。实验会话另存 data/chatbi_main_agent_lab.sqlite3，不自动迁移旧会话。使用原有 .env 或侧栏的 DeepSeek Key、模型与只读数据库账户；不要上传密钥。

## 设计与调用链
当前问题 + 最近12轮用户/助手消息 + 最多12条近期有效证据索引 → 主模型（标准 OpenAI 兼容 tool_calls）→ 直接自然语言回答，或调用注册工具 → Python校验参数、执行工具 → tool role 返回结果 → 模型继续决策/回答。

不强制每轮解析意图JSON。不通过关键词决定会话是否延续。仅在标准指标查询工具内部构造 QuerySpec，沿用原有 NL2SQL、SQL AST 安全门、时间/结果形状检查、指标独立聚合；未移除任何原有数据库约束。复杂聚合仍由原 NL2SQL 聚合路径处理。本分支未完成确定性SQL编译器、完整SQL业务语义验证、混合RAG或完整的原Agent报告验证流程。

工具：query_metric（单指标，1–2个明确月份范围，分期独立查询）；query_flexible（复杂聚合自然语言问题及明确月份范围）；metric_definition（知识库）；reuse_evidence（读取/绘制历史聚合证据）；rank_quarter（确定性排名，排除边界季度）。双期比较若按时间先后传入，程序独立计算差额及相对变化。每轮最多7次主模型请求、10个工具调用、4次逻辑NL2SQL请求，每次最多修复一次；同名同参数本轮去重。模型只提出工具参数，程序执行；工具参数不能直接提供SQL。读库仍通过原有只读账号与安全门。

## 自动评测：真实环境
```powershell
python -B -X utf8 evaluation/run_main_agent_lab_eval.py --live --variant lab --limit-groups 1
# 对照实验（消耗更多 API）：
python -B -X utf8 evaluation/run_main_agent_lab_eval.py --live --variant both --limit-groups 4
```
脚本在本机使用现有 .env 中的 DEEPSEEK_API_KEY / CHATBI_DB_PASSWORD / DEEPSEEK_MODEL（可选）。4组19轮对话，每组重新开始；both 会对两个版本分别运行。自动检查只核查部分调用次数、结构/结果存在性；所有回答及指标、期间、筛选、SQL业务语义均需人工核验，不能把自动检查当准确率。输出 evaluation/runs/main_agent_lab_*/turns.jsonl、summary.json。可先运行第一组降低成本。真实模型是否兼容 tool_calls 尚待实际验证，不自动回退为旧语义解析器。

## 离线测试及限制
新增20项检查，模拟API响应与查询后端；涉及真实SQLite往返、工具角色/编号配对、跨澄清保留证据、非法参数、查询预算、历史绘图、独立期间聚合和边界季度排名。未运行真实DeepSeek、MySQL、Streamlit、SQLGlot；详见测试日志。原工作台可直接继续使用。模型可能选择错误工具、指标、日期或遗漏筛选；程序验证的是工具结构与生成SQL相对于工具参数的部分约束，不证明工具参数完全符合用户需求；自由文本答案没有独立事实验证，UI独立显示证据及计算结果。证据索引只提供最近12条，不保证任意长历史语义召回。实验版仅支持月范围的工具查询，不应作为生产版或最终项目交付。若实验结果优于旧版，再集成原有复杂Agent分析能力与后续可信计算模块。真实评测未完成之前，不主张架构准确率提高。
