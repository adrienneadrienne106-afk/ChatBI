# ChatBI V6.4.2 时间粒度契约与历史评测修复

## 安装
累计增量包包含 V6.4.1 Fact Bank、Benchmark v1 及本次修复的覆盖文件；最低要求已安装 V6.4.0。已有 V6.4.1 + Benchmark 的项目也可直接覆盖。关闭工作台，备份当前项目或提交 Git，确认旧实验已经结束再解压到 D:\projects\ChatBI。不会覆盖原始CSV、.env、知识库、向量模型、会话或运行结果。

## 变更
- `src/chatbi_period_equivalence.py`：严格验证月份与覆盖范围，拒绝重叠、无效月份。单自然月整体值与该月分组值等价，不做数值聚合。
- `evaluation/benchmark/metrics.py`：仅在目标均为单自然月且证据范围为目标子集、分组键及行数合法时允许按月证据；最终仍要求全部目标分组和数值一致。多月整体聚合不能被月度结果替代。自动数值匹配仍需人工核对SQL业务范围及最终文字。
- `src/chatbi_request_risk.py`：同口径、可信、无额外筛选证据支持单月方向核验；核验依据完整月份键，不按行位置推断月度方向；不放宽不可信、截断、跨区域等限制。
- `src/chatbi_main_agent.py`：统一增加时间统计粒度提示契约。连续期间的单值问题默认整体聚合，明确按月或趋势才分组；比较多段期间分别整体计算。保留模型自主判断，不增加关键词强制路由，也不静默改写模型参数。不能保证理解正确，须真实API验证。版本 main-agent-period-contract-1。
- `evaluation/benchmark/rescore.py`：用原始日志和冻结题库重评分到新目录；保留原始manifest副本，单独保存rescore_manifest.json（源文件及评分器哈希、差异）。原始输出、资源用量、模型前提判定不变，人工评分不复制。严禁用输出目录恢复旧实验。

## 本机测试（无 API）
```powershell
cd D:\projects\ChatBI
python -B -X utf8 evaluation/test_period_equivalence.py
python -B -X utf8 evaluation/test_benchmark.py
python -B -X utf8 evaluation/test_request_risk.py
python -B -X utf8 evaluation/test_fact_bank.py --live
```
最后一项需要本地MySQL，不调用DeepSeek。23项新增测试通过，12个其他离线回归脚本正常退出；SQLGlot实测被跳过（开发环境缺依赖）。

## 历史重评分（无 API）
```powershell
python -B -X utf8 evaluation/benchmark/rescore.py "旧实验目录完整路径" "新建重评分目录完整路径"
```
新目录不能已经存在。此次使用用户上传的72条记录实际回放，仅P12六条数值评分由False变为True。六条前提核验单独回放由uncertain变为supported；这个回放不改旧结果中的模型回复或前提状态。原始数值匹配率和修正后数值匹配率应分别保留，非正式盲测。

## 下一步（真实API，先不要跑正式60题）
```powershell
python -B -X utf8 evaluation/run_benchmark.py --live --split pilot --limit 4 --repeats 1 --require-dense
```
24次任务用于开发回归，非独立测试。包括单指标、复购率粒度及州筛选。此版本Fact Bank已接入，跨版本Token不能单独归因于粒度提示。若需要评估提示效果，应固定其他模块并设置提示开关，使用事先冻结的新问题（整体、趋势、跨期、多轮、歧义），比较相同问题的参数匹配和任务完成率。正式60题在第二重结论验证完成后再审核冻结执行。

工作台：`python -m streamlit run app_agent_lab.py --server.port 8507`。

## 限制
没有运行真实DeepSeek、MySQL或Streamlit；不宣称修复模型的复购率错误。原有SQL安全验证不变，Fact Bank的最终自然语言结论核验尚未实现。当前月等价规则仅覆盖自然月，不涵盖任意日/周、季度等价或未完成月业务覆盖问题。
