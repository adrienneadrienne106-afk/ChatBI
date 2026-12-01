# V6.0.6 · scope-5：展示要求与独立指标取数

## 根因
2026-11-28 用户日志：`详细画图分析2018年5月和6月的平均履约时长及差评率的变化` 走 light 路径，但 trace.metrics=[]，检索却命中两项指标。原 `simple_catalog_request()` 未接受展示词“详细画图”，因此 `independent_scopes()` 返回空组。模型两次构造 months UNION ALL、fulfillment、reviews 三个 CTE；现有 guard 的 resolve 只追溯 exp.Select 派生来源，不追溯 UNION，故 m.month 无法通过公开维度溯源。两次都在聚合门拒绝，SQL执行次数0。

## 修改
- `src/chatbi_query_v6.py`：展示要求与标准指标识别兼容；未知筛选、维度、关系分析保持保守分流。独立查询提示不构造额外月份表，图表由界面产生。**guard、check_population、check_focus 和日期校验未放宽**。
- `src/chatbi_agent_v6.py`：没有证据且查询失败、报告未生成时，不解析空字符串；仍保留 error、失败日志和缺失指标。版本 scope-5。
- `src/chatbi_analysis_v6.py`：从未截断、有效且互不重复的单指标两期样本生成图表数据，单位独立。
- `src/chatbi_ui_v6.py`：明确要求图表时将两期图表直接显示在比较结果下；显式折线图用折线，否则用柱状图。标注单位、证据。显示 scope-5。
- `evaluation/test_v606_chart.py`、`evaluation/v606_chart_evidence.json`：复现失败SQL并回放此前成功日志中的两条独立SQL和历史结果。没有使用实时API或数据库。

## 检查
本轮新增18项检查通过；9个脚本退出码均为0，源码编译通过。详见 `scope5_test_log.txt`。本环境没有SQLGlot或Streamlit，真实AST及部分依赖测试跳过，UI未进行浏览器验收。无实时DeepSeek/MySQL连接。测试在缺少SQLGlot时明确用模拟校验器，不能替代真正的安全校验。原始失败SQL的实际解析与独立SQL实际解析测试将于用户本地依赖可用时执行。

## 安装和验收
关闭Streamlit，备份并将累积补丁解压到ChatBI根目录覆盖同名文件。无数据库、凭据、历史对话覆盖。运行 `python -B -X utf8 evaluation/test_v606_chart.py`；再运行 `python -m streamlit run app_v6.py --server.port 8506`，确认侧栏 scope-5。新会话输入原题，确认两项证据、两次独立取数、两张不同单位图、真实状态。历史参考值11.42→9.24天、11.93→10.77%；不是本次重查结果。若仍失败导出整个会话JSON。此修复不保证任意复杂表达均可独立解析；复杂SQL血缘验证留给V6.1。
