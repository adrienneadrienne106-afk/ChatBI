# ChatBI V6.5.2 — Fact-ID 确定性报告

## 安装
以已安装 V6.5.1 和 V6.6 实验补丁的项目为前提。关闭工作台及实验进程，备份项目，解压本补丁覆盖到 `D:\projects\ChatBI`。不替换业务知识、SQL编译器、Fact Bank算子、已有题库、历史日志或数据库。不要用新版本恢复旧 manifest 的实验。

## 修复内容
- 新输出协议为 `{"reports":[{"type":"fact","fact_id":"D-实际编号"}]}`。一次引用完整派生事实，而非逐条复述数字。标准指标取数用 `{"type":"values","evidence_id":"实际编号","metric":"指标ID"}`；非标准证据/图表用 `{"type":"table","evidence_id":"实际编号"}`，后者仅展示实际已进入视图的证据，不认证分析结论。
- 只接受本轮查询、显式复用或实际分析使用的证据；事实来源、指标、统计范围及既有信任约束保持不变。未知ID、非法字段、重复引用、混入自由文字或模型自填数字等仍拦截。完整性检查复用声明契约，缺少唯一匹配证据则明确提示；模型声明本身不代表用户意图已经验证。
- 比较：显示两期值、净变化、方向、相对变化，率指标净变化为百分点；排名：显示全部要求名次与边界并列；占比：显示明确合计分母和完整分组值；贡献：显示总净变化分母、各组基期/本期/净变化/贡献率，不截成20组；结构分解：显示两期条件差评率、总净变化、组内与结构效应及分桶权重，采用正确分桶边界；描述统计：显示完整统计量。
- 输出格式错误、长度截断或其他未返回完整报告时，禁止发布候选自由文本，利用已经成功计算的可信事实与声明契约安全恢复。状态 `recovered_fact_report` 保持 partial（原候选没有通过，不能算完整成功）。如果模型只选择原始取数/表格而已有派生分析被遗漏，补充已有分析并标记 `supplemented_fact_report`、partial。没有可信分析事实时不编造；仍显示已有证据和失败提示。新模式下，固定配送分解算子的 `dimension=null` 可规范化为 `group_name`，不放宽其他不合法参数。
- 新模式将分析工具返回的完整行压缩为 fields + rows 数组（不隐藏结果，仍支持后续规划）；最终输出只需引用ID。程序渲染、恢复和完整性补全本身没有新增SQL或LLM调用。总Token、实际耗时仍需真实对照。
- 工作台增加 Fact-ID 确定性报告开关，默认开启；关闭保留旧claims模式。已渲染的派生表不在下方重复展示，原数据保留于Fact Bank审计。主Agent类参数 `enable_fact_report` 默认为False以兼容旧脚本；工作台和架构实验默认开启。

## 本机验收（无需 API）
```powershell
cd D:\projects\ChatBI
python -B -X utf8 evaluation/test_fact_report.py
python -B -X utf8 evaluation/test_final_eval.py
python -B -X utf8 evaluation/test_benchmark.py
```
预期分别通过92、25、29项固定/模拟或实验框架检查。可选：用上次36条真实JSONL日志回放：
```powershell
python -B -X utf8 evaluation/test_fact_report.py --replay "evaluation/runs/benchmark_实际旧目录/raw_results.jsonl" --output "v652_replay.json"
```
本环境使用实际旧记录重建 C2/C3 的24次 Fact Bank，并核对旧事实编号和独立标准答案、全表渲染。13次原候选失败（10次格式拦截、3次输出未完整）都可从已有数据恢复报告；其余11次也覆盖了恢复路径。全部使用旧查询和工具调用参数，没有重新运行LLM或MySQL，不代表新版真实准确率。16个原有脚本正常结束；SQLGlot真实AST测试因环境未安装而跳过；未在本环境启动真实Streamlit。

## 工作台
```powershell
python -m streamlit run app_agent_lab.py --server.port 8507
```
浏览器打开 http://localhost:8507。三个开关（结构化结论核验、任务完整性、Fact-ID确定性报告）均打开。可按 `evaluation/benchmark/report_acceptance_cases.json` 四道额外手工验收题检查主回答和表格。其标准答案独立来自Pandas原始CSV，未额外经过SQLite审计，非外部盲测；不改变冻结的 pilot/analysis/candidate 题库。若要重现此附加参考文件，可运行 `python -B -X utf8 evaluation/benchmark/build_report_acceptance.py`，不影响现有题库及审计。

## 同版本真实实验
C1/C2/C3保留上一版输出策略；C4使用结论核验、完整性及Fact-ID报告。新 `--experiment report` 默认C1/C3/C4，固定其他条件，按题交错运行。旧 `--experiment conclusion` 默认仍为C1/C2/C3。可按预算指定 `--methods C4` 仅做新版预验收，或 `--methods C3 C4` 只比较输出修复；但正式比较建议同次运行C1/C3/C4，不与历史版本混为同一轮。C4与C3是整个输出策略对照（协议、展示、恢复、压缩工具结果及固定配送契约规范化），不是纯核验函数消融。
```powershell
python -B -X utf8 evaluation/run_benchmark.py --dry-run --experiment report --split analysis --repeats 1
python -B -X utf8 evaluation/run_benchmark.py --live --experiment report --split analysis --repeats 1 --require-dense
```
36次任务；每个独立题12，3组各一次。上传 summary.json、raw_results.jsonl、conclusion_audit.csv、review.csv、manifest.json。conclusion_audit 新增 candidate_status、finish_reason、rendered_fact_n、recovered_fact_n。旧candidate被拒绝但成功恢复的结果须分别记录；不能把恢复视为原始候选核验通过。人工审核以可见回答/表格和独立gold为准，分析专项自动numeric endpoint仍为null。若输出降级但可见报告正确完整，可以人工判定任务成功，同时保留降级标记；仍要核对范围与显示。未经人工审核不报告正式任务准确率。

正式60题架构实验默认启用新报告模式；如需旧输出对照可用 `--fact-report-mode off`，不得混合不同配置的实验。冻结后再运行，`--confirm-reviewed` 仅在真实完成独立审核后使用。不要根据候选集结果继续调参。旧V6.6的其他规则和指标保持适用。
