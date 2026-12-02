# ChatBI V6.5.1 · 声明任务契约与确定性补全

## 升级
基于 V6.4.0 或以上，关闭工作台及正在运行的 benchmark 后，将累计升级包解压到项目根目录，覆盖同名文件。请备份原项目，旧实验目录不修改。此包不包含数据库、API Key、模型权重或向量索引。

```powershell
cd D:\projects\ChatBI
python -B -X utf8 evaluation/test_answer_contract.py
python -B -X utf8 evaluation/test_conclusion.py
python -B -X utf8 evaluation/test_benchmark.py
python -m streamlit run app_agent_lab.py --server.port 8507
```

普通测试 PASS_COUNT 46（41个固定检查 + 5个模拟集成），如有 V6.5.0 开启核验的原始 pilot 日志，可加 `--replay "实际路径\raw_results.jsonl"` 复现额外两例（共48）。`--output` 可保存JSON。无需 API。真实MySQL、SQLGlot和DeepSeek仍须本机验证。

## 设计
- 结构化 `declare_analysis(requirements)`：模型在取数前一次声明1–4个任务。可以与查询同批调用（声明排在查询前），不强制每轮调用，不能事后修改。指标、明确期间、粒度、维度、客户州为约束；rank 另有方向和Top-K。模型解析意图，不用关键词硬编码题目。
- 支持 values、compare、rank、share、describe、contribution、delivery_decomposition、chart（后者仅检查展示指令）。普通简单查询不声明则使用V6.5原始轻量断言核验；不认证完整性。特殊全年可比季度排名仍使用rank_quarter。开放式灵活SQL、因果识别、复杂筛选等不冒充支持。
- `complete` 只访问本轮取得或显式复用的可信标准证据；严格匹配指标、区域、粒度、期间；比较允许单自然月的period/month等价，但不能把整段多月复购率替换为月度值。相同范围多份候选则保守拒绝，不能任意挑选。复用 Fact Bank 现有算子。比较/排名等自动补全不发SQL、不调用LLM；不做额外的自动重试。只在声明满足且候选核验未失败时，以程序生成的分析结果作为主回答；模型候选仍存于审计。候选非法时仍显示降级提示，独立已核对事实可单列补充。缺少证据则明确列出未完成项。
- 已通过 check_premise 的 supported 可在没有声明时补充比较事实（从相应可信证据重新计算）；uncertain 不提升。错误前提的旧版纠正路径保持不变。
- 排名与占比仅针对可信返回集，不推断数据库绝对完整。并列名次按既有算子保留；大表完整派生事实在工作台独立展示。图表指令不证明浏览器成功渲染。未验证SQL证据不提升。
- 不开放未验证的自由文本建议或因果归因。程序模板比原始自由回答更自然，但不是任意自由文本校验。
- 核验状态与任务覆盖独立：`verified_structured_claims` / `evidence_only` / `evidence_only_fallback` 等旧状态保持；`completeness.status` 新增 `not_declared`（无声明，不证明完整）、`satisfied_declared_contract`（仅声明任务满足）、`incomplete_declared_contract`（有未完成项）、`not_evaluated`（已声明但提前终止）。无声明时不能称完整性通过；声明可能遗漏用户意图，仍须人工评审。任务级状态对声明未完成标partial。程序不会为补全另发SQL或额外LLM请求；新增工具定义、声明本身占用上下文及工具预算，模型若独立声明可能增加一轮。

## 实测步骤
先在工作台测试 P07 排名、P12 比较和其他不同表达/区域/指标的组合问题；例如“2018年5和6月差评率的变化及百分点评价”“2018年第二季度各州销售额前三名”“2018年5至6月配送差评率结构与组内效应，SP州”。查看声明任务覆盖、派生事实、原始候选与SQL追溯。

```powershell
python -B -X utf8 evaluation/run_benchmark.py --live --split pilot --methods M5 --repeats 1 --require-dense --conclusion-mode enforce --answer-contract-mode enforce
```

对照 V6.5 的输出模式（同版代码但不启用新契约）：

```powershell
python -B -X utf8 evaluation/run_benchmark.py --live --split pilot --methods M5 --repeats 1 --require-dense --conclusion-mode enforce --answer-contract-mode off
```

完整自由文本基线仍为 `--conclusion-mode off`。独立运行仅作开发诊断，非交错正式实验。新版 `conclusion_audit.csv` 中含完整性状态、声明数量、满足数量、补全次数及明细；`summary.json`、HTML列出状态分布。不要将契约满足率等同于用户任务成功率。保留原始历史实验。完成本机验收及独立审核候选测试集后，才冻结版本进行正式实验。

## 验证限制
新增48项检查全部通过（含两项历史回放）。P07的排名声明由开发者从已知问题人工提供，P12使用旧日志的实际已确认前提；都不是新版本真实模型预测。14个原有回归脚本退出码0；真实AST因缺SQLGlot跳过。没有验证真实DeepSeek工具参数兼容性、MySQL、Streamlit或BGE在线运行，也没有测量真实Token开销和泛化准确率。
