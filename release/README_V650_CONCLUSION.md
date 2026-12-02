# ChatBI V6.5.0 — 结构化结论可信验证

## 安装
本次为 V6.4.0 以上的累计增量包：包含 V6.4.2 的全部覆盖文件及 V6.5 新增修改。结束实验、关闭 Streamlit、备份项目后解压覆盖 D:\projects\ChatBI。不会覆盖 .env、原始数据、知识库、向量模型、会话数据库或历史实验记录。旧实验的 manifest 与新源码不一致，不应跨版本断点续跑。

## 核心设计
原有 SQL 验证、Fact Bank 与分析算子不变。主 Agent 在数据任务最终轮输出严格 JSON `{"claims":[...]}`；程序只接受三种结构化断言：
- value：指定本轮已查询或明确复用的 evidence_id、metric、group、value；配送分桶另指定 delivery_bin。程序查 Fact Bank，检查事实存在、指标、分组、契约与证据可信状态。整数必须精确，其他数值接受精确值或 ROUND_HALF_UP 两位小数。
- derived：指定当前分析算子产生的 fact_id、row（0起）、field、value；检查来源、字段及数值/方向/未定义值，使用确定性派生事实。单位（百分比、百分点、计数等）、统计范围和局限均由程序生成，不信任模型的自由文字。
- table：仅选择本轮证据表，不能升级为已核验分析结论；适用于暂不支持结构化事实的灵活 SQL，或用户只需表格/图表。

所有断言必须通过才发布规范化事实，任一错误即整体降级，保留下方数据、图表、程序分析事实和提示。无额外模型修复调用、无额外 SQL；模型调用、Token 和时间的端到端变化仍需要实测。原始候选文本保存于结论核验审计，不作为主回答发布。自由文本仅用于无证据的交流（明确未核验）；请求风险工具的文字判断也未核验。不能保证用户需求完全覆盖，不能证明任意自由文本、源数据或因果结论。即使所有断言正确，模型仍可能选择错误但真实的事实或遗漏用户需要的结论；任务成功率仍需人工核对。部分灵活查询仅显示证据，牺牲自然语言解释的灵活性。

## 开关与统计
- 工作台侧栏“结构化结论核验”默认开启；关闭为同版自由文本对照。
- MainAgent Python 构造函数 `enable_conclusion=False` 默认兼容旧调用，工作台和新版 Benchmark 显式开启。开启要求 Fact Bank。
- `--conclusion-mode enforce`（Benchmark 默认）或 `--conclusion-mode off`。六组 SQL/检索对照内部使用相同结论模式；manifest 记录该设置。不能与旧版本混合归因。
- `conclusion_verification.status`：verified_structured_claims（所选断言核验一致，不是任务准确率）、evidence_only、evidence_only_fallback、unverified_no_evidence、request_decision_unverified、program_premise_correction、incomplete、disabled。保留旧字段 prose_verification=not_independently_verified，避免声称验证任意自然语言。
- Benchmark 新增 conclusion_audit.csv、summary.json 中 conclusion_status_counts、HTML 结论状态表；人工盲评表增加 analysis_facts。历史记录无此字段则为 not_recorded。数值自动匹配评分不变。

## 本机无 API 验收
```powershell
cd D:\projects\ChatBI
python -B -X utf8 evaluation/test_conclusion.py
python -B -X utf8 evaluation/test_fact_bank.py --live
python -B -X utf8 evaluation/test_period_equivalence.py
python -B -X utf8 evaluation/test_benchmark.py
```
第一项应为 PASS_COUNT 82（72 个手写固定挑战：25 个有效断言、1 个表格展示、46 个非法/错误断言；10 个模拟集成检查）。第二项需要本机 MySQL。开发容器实际运行前述固定挑战及模拟集成，13 个旧回归脚本正常结束，Fact Bank 原始 CSV/SQLite 与 pandas 验证通过。SQLGlot 真实 AST 测试因缺依赖跳过，未进行真实 DeepSeek、MySQL、Streamlit 或 BGE 实测。挑战集是作者设计的有限契约测试，不是外部盲测，不代表最终回答正确率。

## 本机真实 API 小规模验收
先在工作台启用结构化核验：
```powershell
python -m streamlit run app_agent_lab.py --server.port 8507
```
建议测试：2018年第二季度的销售额；2018年5月至6月每月销售额并比较变化率；2018年1月销售额前三州及并列排名；2018年5月至6月配送分桶条件差评率结构分解；只看SP州呢；画个图；净利润是多少。

随后仅跑固定 Top-5 + 编译优先的12题开发回归：
```powershell
python -B -X utf8 evaluation/run_benchmark.py --live --split pilot --methods M5 --repeats 1 --require-dense --conclusion-mode enforce
```
同版自由文本开发对照：
```powershell
python -B -X utf8 evaluation/run_benchmark.py --live --split pilot --methods M5 --repeats 1 --require-dense --conclusion-mode off
```
两个独立运行仅用于初步调试，缓存与运行顺序未控制，不是严格配对消融。正式结论模块消融应在冻结的相同任务上交错运行开/关两种方法，保留失败与人工审核。不要急于启动60题正式实验：先检查格式遵循率、降级率、覆盖率、任务成功率及正确任务成本。提交 summary.json、raw_results.jsonl、conclusion_audit.csv 即可进一步诊断。
