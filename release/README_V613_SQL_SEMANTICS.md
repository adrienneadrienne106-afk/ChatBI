# ChatBI V6.1.3 · AST 业务语义验证（候选版）

## 1. 基线与安装

基于已交付 `V6.1.2 SQL Compiler` 及 `V6.1.2 period contract` 修复，主 Agent 版本 `main-agent-ast-semantic-1`。本补丁只覆盖列出的源码与新增评测文件；不覆盖原始数据、MySQL 配置、历史会话或原工作台入口。请先关闭 Streamlit、备份项目，再解压覆盖到项目根目录。要求原有项目依赖（尤其 SQLGlot）。

```powershell
cd D:\projects\ChatBI
python -c "import sqlglot; print(sqlglot.__version__)"
python -B -X utf8 evaluation/run_semantic_eval.py --split all
python -B -X utf8 evaluation/test_sql_semantics.py
python -m streamlit run app_agent_lab.py --server.port 8507
```

前两项评测不连接 MySQL、不调用 DeepSeek。首次运行评测保存结果，不要求先达到预设目标；若本地 AST 回归测试断言失败，保留全部输出并检查具体差异，不要删除 unknown 或改变测试真值。将 `evaluation/runs/semantic_*/summary.json`、`cases.json`、`supplemental.json` 发回。`--split dev` 或 `--split holdout` 可单独运行。`--check-targets` 可让脚本在预期状态不一致时返回非零退出码（仍保存日志）。

## 2. 实际接入

- `src/chatbi_sql_semantics.py`：独立 AST 验证模块；用 SQLGlot 解析，按实际表别名解析列来源；比较审核过的公式及谓词表达式，检查明确的错误口径、原始子表 JOIN、时间范围和聚合粒度。校验绑定可信工具请求中的 focus/spec、指标契约指纹、元数据主键；不使用模型生成的口径说明作证明。
- `src/chatbi_query_v6.py`：原有只读安全、聚合门、总体、日期和 focus 检查之后，数据库执行之前调用语义验证器。`fail` 反馈具体原因，整个查询共享原有最多一次修复预算；第二次仍失败则终止。`unknown` 可在原有门全部通过后执行，但明确标为未验证，未接入独立计算复核。原 V6 工作台与旧编译器基线默认 `semantic_mode='off'`，不强行改变历史基线。`shadow` 只记录，不拦截；不得当作可信结果。
- `src/chatbi_main_agent.py`：新主 Agent 默认 `enforce`；标准编译器仍走原有审核过的契约及安全检查，本轮没有对编译器做独立 AST 认证，也未修改其公式。旧历史兼容，旧 safety-only 证据复用时标为业务语义未确认。
- `app_agent_lab.py`：显示 `business_semantics_unconfirmed` 或 shadow 失败的警告、保留追溯日志；正常自然语言回答、历史记忆和工具调用机制保持不变。

| 状态 | 含义 | 处理 |
|---|---|---|
| pass | 当前限定规则均匹配 | 继续原有只读执行、结果检查 |
| fail | 命中明确契约矛盾 | 一次受控修复，仍失败不执行 |
| unknown | 未覆盖、等价关系未证明、检查异常等 | 不冒充 pass；保留旧安全门，显示未确认；后续独立复核 |

本模块不是任意 SQL 的数学等价证明；SQL 安全仍是独立层。MySQL 权限不由该模块替代。业务语义 pass 不证明数据本身完整、模型选对了指标或报告叙述正确。

## 3. 当前验证范围

7 个核心指标的标准单指标、无额外业务筛选、单个期间、直接 SELECT 查询。涵盖审核过的公式、分母、总体、日期字段、日历分组与直接订单键内连接。例如销售额应为已送达商品价格 SUM，而非支付金额、运费或额外原始支付明细关联导致的重复；差评率分母为 1~5 分有效评价、分子为 1~2 分，不自动过滤为 delivered。

CTE、窗口、复杂表达式、OR 多期间、额外维度、多指标组合等一般返回 unknown。对复杂查询仅额外识别一个受限的 NULL 配送时长分箱风险：CASE 的所有分支都用 NULL 传播的时长表达式与常量比较，ELSE 标长尾，局部原始订单/评价查询没有排除 NULL。符合窄模式时拒绝，否则仅提示或 unknown，不做通用 lineage 证明。历史真实 SQL N01 与最小修正 N02 作为补充样本（N02 也不宣称全部正确）。

## 4. 评测设计

`evaluation/semantic_challenge_v613.json` 为预先构造的 60 个手工样本：20 个标准正确、20 个明确错误、20 个语义等价（以业务口径为准，不保证数据库中间舍入完全相同）。固定 dev 40、holdout 20；保留组由同一开发过程设计，不是外部盲测。`truth` 与 `expected` 分开：正确等价的复杂 SQL 可能预期 unknown。预设状态目标为 pass 36、fail 20、unknown 4，**均非实测成绩**。

脚本分别比较只读 SQL 安全检查、现有聚合/总体/日期/focus 门、AST 验证器单独结果及两层组合。分别统计正确拒绝错误、正确 SQL 误拦截、unknown 数量、明确结论覆盖率、错误未拦截数、验证耗时。组合 unknown 允许执行的当前策略仍可能放行错误，不能把 unknown 从错误未拦截率分母中剔除。评测未执行数据库，不评价数值一致性、整套 Agent 意图或回答准确率。保留原始 12 题编译器对照实验，避免混淆任务和指标。

## 5. 本次实际测试（非真实 AST 评分）

- 新增 `test_sql_semantics.py`：20 个模拟控制流、独立 SQLite NULL CASE 行为及挑战集元数据检查全部通过；额外 1 项依赖缺失返回 unknown 检查通过。
- `test_sql_compiler.py`：59 项通过；真实 SQLGlot 检查跳过。
- `test_main_agent_lab.py`：20 项通过（模拟原生工具调用）。
- `test_v612_period_contract.py`：34 项通过。
- 所有变更 Python 文件通过语法编译；4 个测试脚本退出码 0。
- `run_semantic_eval.py --split all` 实际启动后因 SQLGlot 未安装退出码 2。当前执行环境安装尝试也失败，**未实际运行 60+2 条 SQLGlot 语义检查，不能报告任何检测率、误拦截率或覆盖率**。本轮没有连接真实 API 或 MySQL。完整日志见 `release/v613_test_log.txt`。

## 6. 学习与面试

AST 将 SQL 解析成树状结构，SELECT 表达式、FROM/JOIN、WHERE、GROUP BY 是不同节点。检查 `SUM(i.price)` 不能只搜索 SQL 字符串中的 `price`，必须从指标投影找到 SUM、追溯 i 的实际数据表，确认聚合粒度及筛选。相同含义的别名替换不应该被当成错误；复杂语义等价不能证明时返回 unknown。

SQL 安全与业务正确性是两个维度：`SELECT SUM(i.freight_value)` 可以安全执行，但不是商品销售额。日期谓词能限制范围，但不能独自证明公式及总体。JOIN 一对多扇出会改变 SUM/COUNT，COUNT(DISTINCT order_id) 也不能自动修复销售额重复。NULL 的比较结果为 UNKNOWN，CASE 不会命中普通 WHEN，因此需要先排除 NULL 或明确缺失区间。三态判定比二值判断更诚实，但 unknown 的后续执行策略必须由风险分级或独立验证补足。

练习：① 手写一段程序，用 SQLGlot 找出最终指标投影、关联表和 WHERE 节点，比较别名改写前后的表达式。② 用 SQLite 构造一笔订单两条商品、两条支付记录，观察 JOIN 后 SUM 翻倍，再用先聚合后关联修正。③ 对历史长尾分箱 SQL 找出两个不同的总体，解释为什么已送达指标与差评率应各自按契约计算、以及为何在按实际配送时长分组时必须额外处理缺失时间。

下一阶段 V6.1.4：在真实 AST 评分基础上，完善 unknown 的分级处理与独立复核，避免未经验证的复杂结果冒充已确认事实；再接回 Fact Bank 结论验证、风险识别和混合 RAG。不要用本候选版的模拟通过率代替实际 AST 指标。
