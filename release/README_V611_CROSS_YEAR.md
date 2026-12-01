# V6.1.1 · semantic-dialogue-3

## 已复现的根因
`src/chatbi_context_v6.py` 的 `_parse` 将来自历史 JSON 的 `periods`（list[list[str]]）直接追加到解析得到的 tuple 列表，最后 `set(found)` 时抛出 `TypeError: unhashable type: 'list'`。修复在函数边界统一为 tuple；不改变 SQL 安全门。用户本轮未提供语义路由详情，因此不能断言线上失败仅由此引起。

## 修改
- `chatbi_context_v6.py`：规范化历史期间类型，支持 JSON/SQLite 恢复后的比较与去重。
- `chatbi_dialogue_v6.py`：语义契约明确 compare 与 replace 的区别；明确新比较期时保留历史单期目标；短期间与仅指明年份的比较存在歧义时只问全年或同期；旧版本业务锚点兼容。记录错误阶段（语义建议或状态构造）。不重试确定性程序异常，也未加入通用模型自动修复机制。
- `chatbi_ui_v6.py`：显示错误阶段及版本号。
- `evaluation/test_v611_cross_year.py`：实际 SQLite 保存恢复；模拟语义建议与查询结果；16 条断言通过。原校验测试的版本断言更新。

## 测试
12 个测试脚本中 11 个退出码 0；部分 SQLGlot 检查跳过，test_v605.py 缺少 SQLGlot 未运行成功。详见日志。没有调用真实 DeepSeek API 或 MySQL；真实语义分类与 SQL 仍需本地验证。

## 本地运行
覆盖累积补丁前关闭 Streamlit、备份项目。不覆盖数据库和历史会话。运行 `python -B -X utf8 evaluation/test_v611_cross_year.py`，再启动 `python -m streamlit run app_v6.py --server.port 8506`。确认版本 semantic-dialogue-3。

新会话依次输入：2018年第二季度配送时长；跟2017相比呢；2017年第二季度（或2017年全年）。也可直接询问“跟2017年第二季度相比”。如失败，导出完整会话 JSON，检查 intent_error_stage / intent_error_detail / semantic_intent。真实查询前不宣称数值。
