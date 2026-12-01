# V6.4.0：确定性指标编译扩展与多指标证据对齐

基于 V6.3.2 累计补丁。本版冻结 RAG 策略，不改变向量索引、指标知识库、原始数据、数据库配置或历史会话。主 Agent 版本 `main-agent-compiler-2`；编译器 `compiler-2`。本版是 Fact Bank 的计算与证据基础，尚不是完整自然语言主张核验器。

## 实现
- 7 → 22 项标准指标：新增支付金额、件单价、下单用户数、购买用户数、复购用户数、复购率、人均消费金额、商品销量、成交商品数、活跃商家数、订单送达率、订单取消率、订单不可用率、平均评价分数、评价覆盖率。其余品类销售额占比、商家销售额、商家订单量继续原有灵活查询路径，不宣称已确定性编译。后两者涉及商家ID公开输出边界，未放宽。
- 固定公式、主键契约、字段来源及指纹检查。复购按所选期间/分组内独立消费者的已送达订单数先聚合，再计算人数/比例；不对月度复购率取简单平均。每个指标独立聚合，不拼接商品、支付、评价明细。有效评价按关联记录、评价覆盖率按订单去重。跨区域独立用户数等非可加指标不得直接求和。
- 支持整体、月/季/年、客户州过滤、单期间州分组；仅商品销售额支持品类分组，其他交叉维度仍不支持。空分母不填零；新增整数计数/评分范围校验；参考复核对所有计数指标使用精确比较。
- `query_metrics` 一次工具调用处理同范围/粒度2—4项已编译指标：预检所有参数和预算，分别调用已有编译器，严格按共同键合并；只显示合并表，保留各自证据ID。`align_metrics` 复用已有2—4份标准编译证据，不查库。两者不进行因果推断或跨指标比值计算。缺失/重复键、非有限值、契约不同、粒度/期间/筛选不一致时拒绝合并，不填零。查询不保证共享事务快照。四次逻辑查询等预算维持原值；两期四指标超出预算会在执行前拒绝。

## 验证边界
- 原始 Olist CSV → SQLite 兼容 MySQL 日期函数执行编译 SQL；独立 pandas 按指标口径复核。224 次执行（202 个唯一参数组合，含22次重复Q2用例），1529 个结果分组，全部达到 rel_tol=1e-10/abs_tol=1e-7；最大绝对差约 1.86e-9。覆盖整体、月/季/年、州过滤/州分组、两期等。结果保存在 `release/compiler2_olist_results.json`。不是 MySQL 或 SQLGlot 解析结果；原始 CSV 与本地导入可能不同。
- 新增35项扩展/对齐检查；原编译器119项离线检查；9个已有回归脚本均成功结束，缺少 SQLGlot 的真实AST部分明确跳过。原 AST 语义验证器范围未扩大到22项；新增标准编译规则独立于 AST 业务语义证明。主Agent工具协议用 mock 测试，不是 DeepSeek 实测。实际 MySQL、API、Streamlit 尚待验证。
- `sql_verification=aligned_compiler_evidence` 表示源编译证据与键对齐，不代表最终自然语言结论正确；`prose_verification` 仍为 `not_independently_verified`。

## 安装与本地验收（PowerShell）
关闭 Streamlit，将累计包覆盖解压到 D:\projects\ChatBI。不要删除模型索引或 `.env`。

```powershell
cd D:\projects\ChatBI
python -B -X utf8 evaluation/test_compiler_expansion.py
python -B -X utf8 evaluation/test_sql_compiler.py
python -B -X utf8 evaluation/run_compiler_eval.py --live --variant compiler --extended --limit 66
```

66例（22指标×Q2整体、5/6月月度、Q2 SP州整体）使用本地只读 MySQL/SQLGlot，不调用大模型；测试脚本记录逐题结果、错误及参考值。`--extended` 仅用于编译器，`--limit 66` 不可省略；原默认列表现为27例（22项Q2+5项旧案例），与 V6.1.2 的12例顺序不同。严格匹配及两位小数容差分开报告。若出现失败，上传完整 `summary.json`、`turns.jsonl`，不要绕过 guard。

真实端到端复测：
```powershell
python -B -X utf8 evaluation/run_agent_context_eval.py --live --variant all --limit 6 --require-dense
python -m streamlit run app_agent_lab.py --server.port 8507
```
仍使用相同6道开发题；评测新增识别 `query_metrics` 的指标选择，保留原数值评测规则。非严格旧/新版A/B，API模型存在随机性。建议手动新会话：2018年5月和6月平均履约时长、差评率分别是多少？→只看SP州呢？→画图。预期同范围2项编译指标用批量工具或独立工具，后续画图复用证据；不要求模型固定走某个工具，不宣称已实测。

下一阶段：在这些有来源的数据之上构建通用 Fact Bank（变化、占比、排名、贡献度），再验证结构化主张；不继续扩展RAG花样。
