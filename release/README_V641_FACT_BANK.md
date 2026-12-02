# ChatBI V6.4.1 · Fact Bank / deterministic analysis operators

## 安装及实验隔离
基于 V6.4.0 + Benchmark V1。**正在运行的旧版 Benchmark 不得覆盖任何源码或评测文件。** 等其结束、保留完整结果和 manifest 后再覆盖，或在另一个项目副本中测试本补丁。旧版断点恢复须使用原代码及参数；新版本的源码哈希会变化。本增量包只修改 `src/chatbi_main_agent.py`、新增 `src/chatbi_fact_bank.py`、修改 `app_agent_lab.py`、新增 `evaluation/test_fact_bank.py` 及本说明，不改题库或标准答案。

```powershell
cd D:\projects\ChatBI
python -B -X utf8 evaluation/test_fact_bank.py --csv
python -B -X utf8 evaluation/test_fact_bank.py --live
python -B -X utf8 evaluation/test_benchmark.py
python -m streamlit run app_agent_lab.py --server.port 8507
```
`--csv` 用真实CSV与SQLite兼容执行路径验证分桶结构分解，`--live` 额外跑真实MySQL（需.env的CHATBI_DB_PASSWORD和依赖）。不调用付费API。`--live` 不会绕过真实SQL安全门。无参数仅测试合成证据与mock工具循环。

## 数据模型
- 原始事实：`F-...`，包含指标、单位、分组、值、期间、区域、契约哈希、原始证据引用与现有验证状态。配送分桶使用独立的条件指标命名，计数和差评率引用对应列。
- 派生事实：`D-...`，包含算子、结果行、源事实ID、源证据ID和范围、局限说明。ID在相同源证据/计算结果下稳定，非数字签名或数据库快照校验。
- 当前轮保存 `result.fact_bank`（raw_facts / derived_facts / excluded_evidence / prose_verified=false）。历史事实可从保存的原证据重新计算，无须查库。历史自然语言不作为计算来源。历史对齐证据须解析回原独立指标证据。
- 已确认标准契约的编译证据，或实验中业务语义已确认且无自定义筛选/维度的标准LLM证据可以纳入；未确认的灵活查询不自动提升为可信事实。配送专用分桶证据另行验证计数与条件差评率。不同查询并不保证共享事务快照。
- 自动收录本轮可用原始事实，不把整份事实库附加到每次LLM提示。主动分析工具仅返回派生结果、来源证据与范围等；完整来源事实索引保留在本地结果中。

## 六种有界算子
`analyze_evidence(operation, evidence_id, metric, base_evidence_id?, base_group?, current_group?, top_k?, order?)`

1. compare：同指标、同区域、同时间粒度，先后不重叠、等月数且在快照完整覆盖范围内。单独两期标量省略分组；一张月度表比较须指定实际标签。计算绝对变化、相对变化和方向；百分比指标的绝对变化为百分点；零基数相对变化为null。等月数不保证等天数。
2. rank：指定 `top_k` 与 `order=asc/desc`，同值并列竞赛排名并保留边界全部并列；只描述返回分组。缺失或部分时间组拒绝，原 rank_quarter 仍用于可比完整季度的专门排名。
3. share：仅 total_orders/delivered_orders/sales_amount/payment_amount/items_sold 等审核过的可加指标；分母为实际返回的互斥分组之和，不冒充全站总量。禁止对复购率、差评率、去重消费者数等求和算占比。
4. describe：极差、中位数、分组等权均值；不冒充订单级总体均值。
5. contribution：两份同维度（州或品类）、同区域、同指标、等月数完整期间证据，必须返回同样的分组键；不擅自将缺失分组填零。贡献=(本期组值-基期组值)/返回组净变化；可负、可超100%，净变化为0时比例未定义。非因果贡献。
6. delivery_decomposition：按 `conditional_negative_review_rate` 条件差评率，以有效评价记录计数为权重。须具备两期各4箱、每箱有效评价数>0。可以用同一月度分桶证据的两个 `month` 标签，或两份整体分桶证据的 `ALL`。中点分解：组内效应=sum((w0+w1)/2*(r1-r0))，结构效应=sum((r0+r1)/2*(w1-w0))；检查两项之和等于总体变化，单位百分点。不识别因果，也不等于标准全状态差评率。

## 交互验证建议
1. 查询2018年5月和6月的销售额分别是多少？变化率呢？
2. 2018年第二季度各州销售额排名前五的是哪些？它们占返回分组销售额之和多少？
3. 2018年5月和6月按州分别统计销售额，比较各州对销售额净变化的贡献（如果分组不齐，应明确无法计算，不补零）。
4. 2018年5月和6月配送时长与差评率分别是什么关系？对这两期条件差评率的变化做组内和结构效应分解。
5. 只看SP州呢？
6. 复购率各州占比能否相加？（应说明不可加。）

检查 `analyze_evidence` 追溯、`fact_bank.derived_facts`、来源范围与SQL执行次数。历史证据的追问理想情况下SQL=0，仍可能调用主Agent模型。

## 验证和边界
45项测试通过（含43项合成证据、模拟原生工具流程及2项真实CSV SQLite/pandas结构分解）。10个原有回归脚本成功退出；实际SQLGlot因环境依赖缺失跳过，未测试真实MySQL/API/Streamlit。部分脚本可能有条件跳过项。无需重建向量索引。新版本 `main-agent-fact-bank-1` 兼容既有历史证据，未改变Benchmark六组开关与题库；但新增工具/提示词会改变端到端Token，旧版本预实验不能与新版本混在同一次实验中。

V6.4.1 只提供可追溯的事实和确定性派生计算。模型仍可能漏用工具、引用错事实或写出不受支持的自然语言，**未实现第二重结论验证**。下一阶段应引入结构化声明（引用事实ID）并核验声明的数值、方向、排名、口径和证据来源；未通过的声明不作为已验证结论显示。不要把本轮工具测试视为完整Agent准确率。
