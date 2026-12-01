# ChatBI V6.1.2 — 标准指标确定性 SQL 编译器

基线：已安装 Main Agent Lab 的 ChatBI V6.1.1。升级仅替换实验分支文件，不覆盖旧工作台、历史 SQLite 会话、原始 CSV、配置或密钥。主 Agent 仍通过原生工具调用理解对话；本次只改造工具执行层。

## 安装及本地验收

关闭 Streamlit，备份项目，将补丁解压至项目根目录，覆盖同名文件。

```powershell
python -B -X utf8 evaluation/test_sql_compiler.py
python -B -X utf8 evaluation/test_main_agent_lab.py
python -B -X utf8 evaluation/run_compiler_eval.py --live --variant compiler --limit 12
python -m streamlit run app_agent_lab.py --server.port 8507
```

侧栏应显示 `main-agent-compiler-1`。第三条命令真实读取本机 MySQL，零模型调用，需要 `.env` 内 `CHATBI_DB_PASSWORD` 及现有 SQLGlot、PyMySQL、python-dotenv 依赖。先验收编译器路径，再比较同一组工具请求的 NL2SQL 后端：

```powershell
python -B -X utf8 evaluation/run_compiler_eval.py --live --variant both --limit 12
```

结果在 `evaluation/runs/compiler_*/summary.json` 和 `turns.jsonl`。NL2SQL 组会消耗 API。另可进行整个对话链路的真实对照实验：

```powershell
python -B -X utf8 evaluation/run_main_agent_lab_eval.py --live --variant compiler_ab --limit-groups 4
```

此对照的 `lab_legacy` 关闭编译器，`lab` 启用编译器；两组使用共用主 Agent 循环及提示词，工具能力不同，不等同于逐字节复现历史 lab-1。后端对照更能隔离 SQL 生成策略的影响。结果匹配指标分别为严格近似数值匹配和两位小数容差匹配，需核对本机 MySQL 是否与原始 CSV 快照一致。

## 实现与边界

- 7 个指标：total_orders、delivered_orders、sales_amount、average_order_value、average_fulfillment_days、negative_review_rate、late_delivery_rate。采用人工审核的固定表达式、连接、筛选，非运行时拼接模型 SQL。
- 时间：一至两个不重叠的闭区间月份对，编译为左闭右开日期范围；period 为各期间整体聚合；month/quarter/year 为时间分组。两个整体期间分别执行，Python 计算绝对及相对变化。拒绝两个期间落入同一时间组的歧义。
- 维度：单期间整体可按客户州分组；仅销售额支持品类分组。七项指标可按合法客户州代码筛选。其他维度、交叉分组、复杂条件与其余指标使用原 NL2SQL 工具；不将不支持的条件静默删除。
- 业务安全：校验指标字典契约 SHA-256、知识库主键声明、限定的时间/州/维度值。SQL 中的日期和州字面量仅来自封闭格式验证后的值，未接入任意用户 SQL；这是白名单构造，不是通用参数化查询。仍调用原 SQLGlot 聚合门、时间范围校验、总体口径检查及只读 MySQL 执行；失败不自动降级绕过安全门。实际数据库主键与文档一致性仍需本地核验。
- 无有效分母或缺失数值不冒充零；COUNT 本身为零时允许。结果检查字段、数值、粒度、截断与范围；分组只代表观察到的组，不保证所有期间有有效样本。历史边界需要提示。
- `compiled_contract_and_safety_checked` 是已审核规则编译并通过现有安全检查，不是独立 SQL 业务语义证明。原有灵活查询 AST 语义漏洞尚未修复。
- 保留主 Agent 的模型调用、历史证据与旧会话复用。语义正确性仍取决于 Agent 选对工具、指标、日期、筛选，模型仍可能遗漏用户条件；自由文本还没有独立事实校验。跨证据计算、通用因果推断和综合风险路由均不属于本轮。

## 实际执行的离线验证

`test_sql_compiler.py`：59 项检查通过；原实验版 20 项检查通过；其余 6 个旧回归脚本正常结束（部分依赖测试跳过）。SQLGlot、PyMySQL、Streamlit、真实 DeepSeek API 与 MySQL 不可用，未执行真实 AST/MySQL 测试。

`check_compiler_olist.py`：读取项目原始 CSV，SQLite 内存库执行编译 SQL（适配 MySQL 日期函数），pandas 独立按记录粒度计算参考值。74 条编译查询、584 个聚合结果匹配，浮点容差 rel_tol=1e-10、abs_tol=1e-7。此为开发集回归，不是独立盲测，不等同于真实 MySQL 精度与方言检查。结果见 `compiler_olist_results.json`；日志见 `compiler_csv_test_log.txt`。可本地重新运行：

```powershell
python -B -X utf8 evaluation/check_compiler_olist.py release/compiler_olist_results.json
```

## 学习复盘

阅读顺序：`src/chatbi_sql_compiler.py` 的 RULES → compile_plans → execute_plan；再看 `src/chatbi_main_agent.py` 的 invoke/query_metric 分支。主 Agent 传结构化工具参数，编译器从受限语法生成 SQL，程序在执行前后校验，结果作为证据回到 Agent。

1. 为什么季度平均履约不能直接平均三个自然月平均值？因为分母订单数不同，必须按原始有效订单计算，或用每月有效订单数加权。
2. 客单价为什么 COUNT(DISTINCT i.order_id)？商品明细是一对多，分母是有明细的已送达订单，而不是商品明细数或所有订单。
3. 为什么差评率与履约时长独立查询？差评率按有效评价关联记录统计且包含全部状态；履约时长按有效已送达订单。共享筛选或直接多对多关联会改变量纲与总体。
4. 为什么使用白名单，而不是接受模型生成 WHERE 片段？模型输出不可信，白名单限定可组合的业务语法与取值，减少注入与口径漂移；只读数据库和 AST 安全检查仍必须保留。
5. 编译器能保证所有回答正确吗？不能。它保障受支持组合的 SQL 构造过程；工具意图、数据质量、真实 schema、结果解释需要独立验证。

练习 A：手写一个只支持销售额及月份范围的编译函数，对非法月份、倒序、注入字符串测试。练习 B：构造两个月各有 2 和 8 个订单的样本，分别计算月均值简单平均和订单加权均值，写断言证明两者不等价。
