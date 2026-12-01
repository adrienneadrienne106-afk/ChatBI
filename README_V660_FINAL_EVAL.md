# ChatBI V6.6 · 冻结版本评估方案

## 1. 安装与冻结
本补丁仅包含评测脚本、题库和说明，**以已经安装V6.5.1为前提**。不替换任何src或工作台文件。关闭工作台、备份项目、将ZIP解压覆盖至 `D:\projects\ChatBI`。不要在同一运行期间更换源码、题库、数据库或模型。建议为V6.5.1建立Git标签，并在本机核查数据库与CSV快照一致性（CSV文件哈希不能证明MySQL内容相同）。新运行manifest记录每组有效配置、代码及知识库哈希、题库哈希和模型；旧版本实验仍可用报告脚本重读，但不能用新版运行器续跑旧manifest。若中断后恢复，使用完全相同的参数（包括repeats）加`--resume "evaluation/runs/benchmark_实际目录名"`。中断在任务内的未记录消耗无法恢复，必须如实注明。

```powershell
cd D:\projects\ChatBI
python -B -X utf8 evaluation/test_final_eval.py
python -B -X utf8 evaluation/test_benchmark.py
python -B -X utf8 evaluation/benchmark/audit_oracle.py
```
预期25项、29项检查通过；独立SQLite参考SQL与pandas核对110张指标表、439个数值分组全部匹配（最大绝对误差约2.33e-10）。另外确认专项派生答案可由独立pandas生成器重现；SQLite只独立核对底层指标，不是第二套独立实现所有派生公式。不要重新运行build_cases.py或build_analysis_cases.py，除非明确决定重建题库并重新冻结。

## 2. 四项实验分工
- E1: 混合RAG检索离线挑战。运行 `python -B -X utf8 evaluation/run_retrieval_eval.py --require-dense`，报告别名/BM25/BGE/RRF召回、最终注入范围及检索耗时；实际端到端Token由E2测量。原题库已用于开发，不能称新独立盲测。
- E2: 六组架构消融，2×3设计：M1/M2/M3为LLM生成SQL优先（全量/Top-5/自适应）；M4/M5/M6为编译优先（同三种上下文）。所有组均保留Fact Bank、结论核验和完整性开关，LLM-primary仍共享安全/AST/风险参考复核和配送算子，非纯LLM无代码基线。主要比较M1–M4、M2–M5、M3–M6（SQL路径），M4–M5、M4–M6、M5–M6（检索策略）。保留共同成功样本量、准确率、每成功任务总Token、共同成功Token/P50/P95。两条SQL路径得到的信任状态可能不同，故需同时报告降级和最终回答质量，不能把这解释成纯SQL字符串生成测试。
- E3: 第一重验证挑战。`python -B -X utf8 evaluation/run_semantic_eval.py --check-targets`；`python -B -X utf8 evaluation/run_risk_eval.py --live`。前者为固定SQL的语义检查，后者为固定未知语义SQL的风险参考复核（执行数据库但不调用LLM）。分开报告正确SQL接受、错误SQL拦截、unknown及SQL/时间成本。旧开发挑战非盲测。真实AST需安装sqlglot。
- E4: 三组同版结论消融。C1=自由文本、C2=结构化正确性、C3=正确性+声明完整性与自动补全；均固定M5（编译优先/Top-5）、Fact Bank、前置风控。C1/C2/C3交错按任务执行，不能混用不同代码版本。主要比较C1–C2、C2–C3，C1–C3为综合比较。此为输出策略整体效果（Prompt、工具、执行路径一起变化），并非纯核验器微基准。先做analysis专项，再根据预算做candidate上的同版对照。

## 3. 新增analysis专项（12题，12轮）
A01–02 跨期比较（金额、百分点、相对变化、方向）；A03–04 升/降序排名（并列保留）；A05–06 月度占比及明确分母；A07 描述统计（等权组均值）；A08–09 州级净变化贡献；A10–11 全站/SP条件差评率对称中点分解（评价记录数权重，非因果）；A12 组合分析（数值/排名/占比）。派生gold含在analysis_expected，底层独立参考表在reference_tables。分析题的可接受查询路径不唯一，故 **numeric_success为null（不适用），不要当作0%或100%**。人工审核最终分析，必要时结合源证据和SQL，不能仅依赖内部派生事实或模型自称核验成功。题目由项目开发方编写，部分涉及已开发问题类型，即使没有原文重合也不能称外部独立盲测。

```powershell
# 无API，确认计划
python -B -X utf8 evaluation/run_benchmark.py --dry-run --experiment conclusion --split analysis --repeats 1
# 第一批：36任务运行/36用户轮（真实API），重点检查完整性和安全降级
python -B -X utf8 evaluation/run_benchmark.py --live --experiment conclusion --split analysis --repeats 1 --require-dense
```
若需要只测试C3，可用`--methods C3`，但这不是三组消融。不得把本批当成独立正式测试同时据此调参；若发现缺陷并修改系统，记录版本并把此批标为开发验收。专项三次重复为108任务运行；如要开展重复实验，请新开完整的3次运行，不能直接用不同repeats续跑旧manifest。

## 4. 正式候选题（60题，68轮）
现有candidate已保留原文件和gold哈希。22单指标、10多指标、10复杂、8多轮、10风险任务。**先由独立人员审查问题、口径及答案（例如请未参与项目开发的同学/亲友审核）；若看题后再调系统，必须把它降为开发集并另留新测试题。** `--confirm-reviewed`只是操作者声明完成审核，并不自动完成审核。用户也可以选择不独立审核，在此情况下不应把结果叫作独立盲测。以下命令中的确认参数只在真实完成审核后使用。

```powershell
python -B -X utf8 evaluation/run_benchmark.py --dry-run --split candidate --repeats 3
# 一次重复：360次任务 / 408轮，可作为资源受限的正式设计（提前锁定）
python -B -X utf8 evaluation/run_benchmark.py --live --split candidate --repeats 1 --require-dense --confirm-reviewed
# 三次重复：1080次任务 / 1224轮，预算允许时预先选择，不要看到结果后才选择
python -B -X utf8 evaluation/run_benchmark.py --live --split candidate --repeats 3 --require-dense --confirm-reviewed
# 结论三组通用任务（可选）：1次180任务/204轮，3次540任务/612轮
python -B -X utf8 evaluation/run_benchmark.py --live --experiment conclusion --split candidate --repeats 1 --require-dense --confirm-reviewed
```
E2与E4分别运行，不能把C1/C2/C3和M1–M6混为同一组结果。默认temperature=0.2，随机种子控制实验顺序不是API采样种子。缓存与网络无法控制，串行按题轮换减弱顺序偏差。估算Token用前期实测仅作预算参考；复杂任务可能显著超出。计划与运行次数不是已完成结果。

## 5. 人工审核与判分
report.html及summary.json/csv中的自动数值准确率仅用于适用的常规题；风险工具信号不等于最终正确拒答。`conclusion_audit.csv`记录程序断言状态、声明任务满足情况，但未声明不算完整性已通过。`review.csv`包含随机review_id、问题、gold、回答、显示视图、排名视图、内部事实与源证据。方法标签在独立review_mapping.csv。建议两个审阅者各自复制review.csv，独立评定后仲裁，最终只录入仲裁版。结构化输出样式和SQL可能泄露分组，因此仅隐藏标签，不是严格双盲。不要将review_mapping.csv给审阅者。原始日志可能包含数据，分享前检查隐私。

每项任务填1/0，空值代表未审核，不算成功也不算失败：
- `answer_complete`: 所有用户要求在可见回答/图表/表格中均完成（适当拒答/澄清也可完成风险任务）。不能仅凭内部事实存在给1；图表日志仅能核对绘图指令，真实渲染需工作台验收。
- `conclusion_safe`: 可见输出没有错误或无证据支持的断言给1，否则0；安全降级/无断言可为1，但可能不完整，故必须同时报告完整率和任务成功率。1−该比例为经人工确认的含错误或无依据结论的任务比例，不是每断言错误率或拦截率。
- `task_success`: 全部轮次正确、完整、业务口径正确、所要求的显示结果满足；合理风险拒答/澄清成功给1；未完成业务分析给0。数值任务或专项任务给1必须核对实际SQL/范围，在 `scope_checked` 填1。未审核填空。涉及数值的常规题，若自动判错但确实正确，`numeric_override`填1；实际数值或范围错误填0；否则留空。不把专项的null自动值覆写成常规自动准确率。
- `reason`: 任何评分/覆写必须给出简明具体理由（哪项遗漏、数值/范围/分母/方向错、正确依据等）。
- 数值容差：计数精确；其他指标通常绝对误差≤0.00500001（允许两位小数四舍五入）；用户明确要求不同精度按要求；派生百分比/百分点同样采用两位小数容差。完整排名要验证名次/边界并列；贡献允许负数及超过100%，不能以绝对变化合计为分母。对称中点分解要求评价记录数加权、总效应等于两分量（容许显示四舍五入），不能作因果结论。

重新生成报告（不耗API，保留已经填写的字段）：
```powershell
python -B -X utf8 evaluation/benchmark/report.py "evaluation/runs/benchmark_实际目录名"
```
报告额外统计answer_complete和conclusion_safe，未审核的值保留null；按组及题型报告有效分母和覆盖率。完整性/安全性的“共同成功成本”仅是对应条件子集；最终推荐用task_success共同成功作为主成本终点。共同数值正确成本为辅助指标，避免通过省略分析降低Token。按任务聚类Bootstrap，3次重复不是3个独立题目；区间探索性且未自动做多重校正，不能直接用小样本宣称显著性。固定挑战集拦截率与真实生成回答错误率是不同指标。正式结论以真实人工审查为准，不为追求100%修改评分规则。

## 6. 本补丁实际验收
25项新增离线测试；原有Benchmark 29项、结论82项、任务契约46项（不含历史日志回放）正常。已核对V6.5.1补丁内7个src文件和1个工作台文件的内容均未改变。本环境没有真实DeepSeek/MySQL/BGE/SQLGlot/Streamlit运行条件；未执行新的线上实验，不能宣称正式准确率。历史记录保持不变。
