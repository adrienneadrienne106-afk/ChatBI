# ChatBI Benchmark v1 — V6.4.0 基础上的统一配对实验

## 目标与处理变量

六组 M1/M2/M3 = LLM 生成主查询 SQL，M4/M5/M6 = 确定性编译优先；每组依次采用 full / top5 / adaptive。所有组使用同一个 MainAgent 基础工具接口、统一后端知识获取、同一业务契约、AST enforce、风险复核、请求风险工具和预算。adaptive 与其他组的候选目录及 search_metrics 工具本身属于处理变量。不是六个历史版本的比较。

`benchmark_llm_primary=True` 仅影响已编译标准指标的主查询执行分支。仍调用 compile_plans 校验共同参数域与结果形状（不执行其主查询 SQL、不将该 SQL 或 gold 注入模型）。NL2SQL 仍可使用知识库原有参考公式/SQL，且在 AST unknown、具备标准参考路径时仍可触发确定性参考查询。配送关联专用算子在所有组共享。因而 M1—M3 是 LLM-primary 基线，**不是无确定性程序的纯LLM**。对于按州筛选/分组，LLM生成路径保留显式条件，但没有完整静态口径证明，结果保守标记为未确认，需要人工检查实际SQL；benchmark允许对齐这些证据但不提升其可信状态。默认生产模式未关闭编译器或安全门。

此版先建立准确率/成本的主实验；不替代后续Fact Bank、第二重结论验证及风险消融实验。后续系统修改后重新冻结版本，不能把本次预实验当成最终独立证据。

## 安装与执行

把补丁覆盖到 `D:\projects\ChatBI`（V6.4.0累计包已包含；不覆盖原始数据、配置、历史或模型）。命令在 PowerShell 执行：

```powershell
cd D:\projects\ChatBI
python -B -X utf8 evaluation/test_benchmark.py
python -B -X utf8 evaluation/benchmark/audit_oracle.py
```

真实 API/只读 MySQL 小规模冒烟（3个单指标、6组，共18个任务运行）：

```powershell
python -B -X utf8 evaluation/run_benchmark.py --live --split pilot --limit 3 --repeats 1 --require-dense
```

完整预实验：12个任务×6组×1次=72任务运行；含双轮对话，共84个用户轮次。

```powershell
python -B -X utf8 evaluation/run_benchmark.py --live --split pilot --repeats 1 --require-dense
```

可用 `--methods M1 M4` 只运行所选组；不应拿不同问题集合的均值直接比较。默认 temperature=0.2、固定种子 20261128 用于任务和方法顺序，不是API采样种子；串行运行，60秒API超时，不启用SDK重试；内部业务修复仍执行。使用.env中的DEEPSEEK_MODEL、API Key及CHATBI_DB_PASSWORD。需要已安装SQLGlot、PyMySQL、OpenAI SDK和本地BGE索引。不重新构建模型；向量索引不就绪默认中止，正式候选实验不允许BM25降级。`--allow-bm25` 仅用于明确标记的pilot降级实验。

正式候选题：60任务×6组×3次=1080任务运行、1224用户轮次。**先完成候选题的独立审核、冻结系统版本（包括Fact Bank及结论验证，如将其纳入被测系统）、核对MySQL快照与原始CSV，再执行。** 不建议现在直接消费这批题。当前候选题为项目作者/助手设计，不是外部盲测。任何题目或系统修改必须记录；用题调参后的结果只能视为开发/回归成绩。独立审核后若修改题库，使用独立参考计算重建gold并运行audit_oracle.py；build_cases.py会覆盖两个题库，只在明确需要重建时使用。

```powershell
python -B -X utf8 evaluation/run_benchmark.py --live --split candidate --repeats 3 --require-dense --confirm-reviewed
```

`--confirm-reviewed` 只是显式确认，不会自动证明独立审核已完成。当前candidate可进一步由未看代码、别名、旧失败题的独立出题者替换/审核。预实验题不与候选题原文重复，但涉及相同业务指标。没有训练/统计功效保证。

运行路径会打印在终端。可在中断后使用相同参数并添加 `--resume "evaluation/runs/benchmark_..."`，已落盘的完整任务不重跑；恢复时校验环境、代码、知识、题库及参数一致。若进程在一个任务中间被杀，该任务的已消耗Token可能无法收集，恢复后重跑；不得将这种日志当成完整成本账。运行时向量降级会写日志并停止，降级记录不能当正式混合RAG结果。

## 评分与报告

自动 `numeric_success` 是任务中所有需数值的轮次均匹配（次数为任务×重复，不是SQL条数）。无数值任务不进入数值准确率分母。对照组的标准答案固定；忽略列/行顺序、允许额外数值列、接受独立分期证据；检查期标签、分组集合、数值、重复冲突及图表复用（无新SQL）。计数精确、其他数值绝对误差<=0.00500001；Top-N可从完整结果中提取前N，最终是否正确呈现排序仍需审核。标准指标需使用词典ID；非标准别名等合法结果可人工裁决。自动数值匹配不证明SQL口径、所用数据、文字结论或任务成功。模型的success/partial不是gold。`risk_signal_success` 仅衡量部分风险工具信号（非最终风控正确率）。

`review.csv` 不显示方法标签，以匿名 review_id 和固定随机顺序呈现任务、gold、回答、证据；不要把 `review_mapping.csv` 给盲审员。SQL口径需结合 `scope_audit.csv`，SQL结构可能泄露生成方式，因此并非完全双盲。人工审核最好两人独立，分歧仲裁；当前框架只收录最终裁决。填写：
- task_success: 1/0（所有轮次正确完整，含必要澄清/拒绝、业务口径、结论、图表及未编造；过程修复成功不直接扣为失败）。
- scope_checked: 1 表示已检查所有数值证据的实际SQL/条件，不等于一定正确；数值任务判成功必须检查。
- numeric_override: 留空沿用自动判断；1/0仅在有理由的人工裁决时填；实际口径错必须覆写0。手工正确结论也应有可追溯证据。
- reason: 必填具体审核理由；不能凭模型自称成功打分。

然后重新生成报告（无API调用，不覆盖已录入审核字段）：

```powershell
python -B -X utf8 evaluation/benchmark/report.py "evaluation/runs/benchmark_实际目录名"
```

输出：raw_results.jsonl（原始记录）、manifest.json（参数/哈希）、frozen_cases.json（题与gold）、summary.csv/json（按方法与任务类型）、paired_comparison.csv（两两配对共同正确效率）、common_success_all.csv（六组共同正确任务）、error_analysis.csv、scope_audit.csv、stage_costs.csv、review.csv、review_mapping.csv、statistical_tests.json、report.html。

重点报告：
- 正确任务Token = 成功任务Token均值；
- Token per Success = 所有适用任务的Token总量 / 成功数（包括失败和修复）；
- 共同正确Token节省率 = 1 - 新方法在相同成功任务上的Token总量 / 基线对应总量；同时列出共同成功样本量。共同成功属于条件性分析，不替代总体准确率和成本；不同方法对的交集不同，六组共同集也单独给出。
- 时间：端到端均值、P50、P95、正确任务耗时及每成功任务耗时。stage_seconds中风险参考计时可能包含子计时，不能直接求和当总时长。
- 输入/输出/缓存命中与未命中Token分别记录；缺失用null，不把未知当0。实际费用需使用真实计费记录与价格；无法主动清除API缓存。交错轮换实验组缓解但不消除顺序影响。
- 配对Bootstrap按任务聚类重抽样，1000次，95%百分位区间；单次配对时提供探索性McNemar精确p值。重复运行不当成独立任务。区间不做多重比较校正；正式报告应预先定义主要比较（如M1 vs M4，M4 vs M5/M6，M5 vs M6）并控制多重检验；小样本区间不代表可靠普遍效果。
- 人工评分未填之前最终任务准确率为null；部分审核的准确率仅是已审核子集。不可用自动数值匹配率代替最终任务准确率。

## 已验证和未验证

29项新离线检查通过；10个已有回归脚本退出0（缺少SQLGlot时真实AST测试跳过）。12个pilot和60个candidate共82轮；独立pandas和手写SQLite参考SQL核对90个指标表、226个数值分组，最大绝对差2.3283064365386963e-10。CSV来源哈希和题库哈希记录在oracle_manifest.json、oracle_audit.json。没有运行真实DeepSeek/MySQL/BGE，也没有测得新六组实际准确率、Token或时间，待本机验证。CSV哈希不证明MySQL数据导入完全一致。当前风险验证消融和最终结论评价仍需后续专项实验。
