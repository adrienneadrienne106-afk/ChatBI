# ChatBI V5.1 增量升级

## 安装
将本包合并至现有 D:\projects\ChatBI 根目录（依赖已安装的 V4、V5 和 V3.1；不覆盖旧版文件）。

```powershell
cd D:\projects\ChatBI
python evaluation/test_v51.py
python -m streamlit run app_v51.py --server.port 8505
```

统一智能问数页默认自动路由。复杂诊断将自动切换到 Data Agent 页面并预填问题；只在明确同年两个季度且日期落在支持窗口时预填时间，否则用默认日期并提示确认。必须手工确认日期并点击执行，不会自动调用模型或数据库。常规问数复用 V3.1。右侧/侧栏可手工选择“仅取数”或“经营诊断”。规则路由不是通用分类模型，可能误判；手动选择是兜底。数据库仍用 chatbi_reader，只读。

## Verifier
V5.1 保留 V5 工具调用循环，最终要求模型返回 JSON claims（最多12条），声明类型：value、direction、rank、intersection、additive。按真实证据、枚举和数值容差验证。两位小数容差 0.005001；排名与集合成员精确验证。允许一次模型修正，受原有轮数和时间预算约束；无法修正时仅显示确定性证据报告。report 主体从数据模板生成；通过校验的声明才允许附加；建议是规则模板与待验证假设，并非自由文本全量事实核验。status=success 表示任务证据完整且模型声明通过；fallback 表示任务证据完整但模型声明未通过或未生成；partial 表示证据不全；error 表示没有证据。`verification_attempts` 可追溯每次校验。

## 评测
12个任务：6 dev、6 holdout。独立标准答案由原始 Olist CSV 经 pandas 计算，覆盖7项指标、优先项、3种下钻维度的真实完整分组及排名。A01是已知案例，不作为新测试。先跑数据库金标校验，再做实际 API 测试：

```powershell
python evaluation/run_agent_eval_v51.py --split dev --gold-only
python evaluation/run_agent_eval_v51.py --split dev --limit 1 --variants v5 v51
python evaluation/run_agent_eval_v51.py --split dev --variants v5 v51
# 冻结后
python evaluation/run_agent_eval_v51.py --split holdout --gold-only
python evaluation/run_agent_eval_v51.py --split holdout --variants v5 v51
```

输出 evaluation/agent_runs/时间戳/{config.json,summary.json,results.jsonl}。对照两版的任务完成率、指标匹配率、下钻匹配率、证据覆盖率、工具成功率、模型声明校验率（仅V5.1）、回退次数、Token及耗时。task_pass允许确定性回退，且不等于完整报告语义准确。V5自由文本与V5.1建议均需人工复核。对照评价时可逐句核查事实准确、覆盖、误导、建议可执行性；不得将自动校验直接称作自由文本准确率。题目使用同一数据库、同一工具集合和相似诊断模板，不能证明跨域泛化。多轮问数/任意时间解析/高级RAG尚未专项解决。真实API需自行验证。`build_agent_gold_v51.py` 可用原始CSV zip生成新文件，禁止覆盖冻结金标：`python evaluation/build_agent_gold_v51.py D:\path\archive.zip --output evaluation/gold_rebuilt.json`。

## 离线测试范围
真实V5证据正反例、路由、模拟Agent修正和回退均已测试。额外SQLite兼容环境金标检查已完成A01-A04；后续因运行超时尚未完成，需用MySQL gold-only检查所有任务。不是实际DeepSeek表现。
