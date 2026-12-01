# V6.1.2 期间标签输出契约修复

真实对照实验的 NL2SQL 9/12 任务失败，18次拒绝均发生在 result_validation：
9次期间标签格式不符，9次输出粒度不符。已有 QuerySpec 明示 YYYY-MM~YYYY-MM，
但 result_table 的通用分类正则排斥 ~。

本补丁仅修改 `src/chatbi_query_v6.py`：只对 period 列允许严格的合法月份范围格式，
要求月份为 01–12 且起始月不晚于结束月；其他分类校验、只读与聚合门保持原样。
既有 validate_standard_result 仍检查已确认范围和行数。不修改编译器、模型提示词、
指标公式、参考值、评测阈值或实验数据。不是 AST 语义校验。

离线回归：`python -B -X utf8 evaluation/test_v612_period_contract.py`，
34项检查通过（9个期间标签、18个错误期间/粒度拒绝、7个非法维度标签拒绝）。
测试数值为固定测试夹具，不代表重新执行被拒绝的 SQL。
真实模型和 MySQL 尚未重跑。保存旧实验，覆盖此补丁后重跑：
`python -B -X utf8 evaluation/run_compiler_eval.py --live --variant both --limit 12`
以修复后的结果作为新的后端对照，不覆盖旧记录。
