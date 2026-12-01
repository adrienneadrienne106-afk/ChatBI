# ChatBI V6.1.1 · query-spec-1

本补丁基于 V6.0.6 scope-5，包含 scope-5 累积补丁的全部文件以及本轮修改；可从原始 V6.0.5 项目或此前 scope 补丁版本覆盖安装。先备份，停止 Streamlit，解压到项目根目录，覆盖同名文件。不会覆盖 `.env`、数据库、会话 SQLite、历史评测原始数据。

## 本轮功能

- `src/chatbi_query_spec.py`：统一 QuerySpec、用户原话回放、标准指标/时间/粒度/展示需求解析、未知条件保留、预检、结果形状校验。时间使用原有完整月解析器，序列化成左闭右开日期区间；不依赖历史模型 SQL 或总结确认用户意图。
- `src/chatbi_agent_v6.py`：自动路由消费同一 QuerySpec；标准多指标逐项独立取数；探索模式将暂定 spec 作为模型上下文，不把父任务全部指标强加给各个子查询。
- `src/chatbi_service_v3.py`、`src/chatbi_query_v6.py`：接收统一 spec，继承已确认时间、补充指标检索/契约、限次修复粒度错误；仍使用原有 SQL 安全门，不承诺语义正确。
- `src/chatbi_insights_v6.py`：经结果形状核验的两期范围标签按确认期间顺序计算比较事实。
- `src/chatbi_ui_v6.py`、`app_v6.py`：版本标识、预检结果、会话 JSON 存储/追溯 QuerySpec；不用迁移 SQLite 表结构。
- `evaluation/query_spec_cases_v611.json`、`evaluation/test_v611.py`：60 个手工编写期望的案例及 24 条附加断言组（含 60 案例整体断言），真实历史记录回放、模拟模型/数据库及临时 SQLite 持久化测试。

## 本地验收（PowerShell）

```powershell
cd D:\projects\ChatBI
python -B -X utf8 evaluation/test_v611.py
python -B -X utf8 evaluation/test_v605.py
python -B -X utf8 evaluation/test_v606_scope.py
python -m streamlit run app_v6.py --server.port 8506
```

确认左侧 `V6.1.1 · query-spec-1`。自动分析、均衡模式，按会话测试：

1. `2018年第二季度商品销售额是多少？` → `跟第一季度相比呢` → `2019年呢` → `2017` → `2017年各月的呢`。
2. 新会话：`详细画图分析2018年5月和6月的平均履约时长及差评率的变化` → `进一步分析配送时长与差评率之间的关系，看看差评主要集中在哪些配送时长区间。`
3. 新会话：`2018年第二季度利润增长了多少？哪些商品的利润最高？`（原有模型数据能力判断路径，完整风险分类仍留到 V6.2）。

预期前两期季度原值与变化、2019 无 SQL/模型调用、2017 保留指标、逐月切换粒度、双指标独立计算并绘图、关联任务不被误扁平为标量查询。导出完整会话 JSON，查看 `query_spec`、`confirmed_time_scope`、`route`、实际 `attempts` 与 `query_trace`。这些是本地验收期望，不是此次云端真实 API 结果。

## 实际验证及边界

60/60 案例的七个期望字段匹配；42 开发案例、18 预留案例均为同一开发过程作者编写，不是独立盲测。43/60 进入 ready，剩余为委托/澄清/超范围，不得将匹配率称为全系统正确率。18 个脚本中 17 个正常结束；4 个脚本明确跳过 SQLGlot 相关检查；`test_v605.py` 因缺少 SQLGlot 无法完成。完整结果见 `release/v611_test_results.json` 和 `release/v611_test_log.txt`。未执行真实 DeepSeek、MySQL 或 Streamlit 浏览器验证。

本轮实现标准请求的规则解析和结构化契约；复杂自然语言仍由现有 LLM 规划/问数模块处理，未新增单独 LLM 意图解析 API，未实现任意复杂筛选的标准化、任意时序指代或风险评分。未完成 V6.1.2 确定性 SQL 编译器、V6.1.3 AST 完整业务验证、V6.1.4 正式对照实验。后续应把复杂请求的语义解析及约束校验渐进纳入统一结构，而非将暂定字段当作已确认条件。
