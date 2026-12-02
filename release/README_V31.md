# ChatBI V3.1 修复包

解压前备份原 src/chatbi_retrieval.py 和 src/chatbi_service_v3.py。将本包内 src 和 evaluation 合并到项目根目录，覆盖两个同名 src 文件。保留 V2、历史报告、题库与其他 V3 文件。

修复：输出格式指代不触发业务对象澄清；评价计数类非目录指标回退全量语义并不注入无关示例；明确默认按下单时间统计。未改变 SQL 安全机制与标准答案。

运行：`python evaluation/test_v31_regression.py`，再 `python evaluation/test_v3.py`，然后 `python evaluation/run_eval_v3.py --split dev --limit 12 --variants v3_full v3_retrieval`。确认后 `python evaluation/run_eval_v3.py --split dev --variants semantics v3_full v3_retrieval`。不要提前使用 holdout。旧报告保持不动，新报告自动包含新代码哈希。

本包基于与本轮报告哈希一致的 V3 代码。已检查 54 道开发集查询的本地门槛及额外规则（评价回退使用模拟目录）；真实 API、MySQL 和真实知识库组合由本地验收。未证明模型准确率提升。
