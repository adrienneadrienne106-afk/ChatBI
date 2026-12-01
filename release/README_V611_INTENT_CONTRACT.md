# V6.1.1 · semantic-dialogue-2

## 根因
用户日志显示 `semantic_intent` 已调用一次且正常结束，随后报 `IntentError: 非法时间/粒度/任务枚举`，无 SQL 执行。上一版对所有意图统一强制检查取数枚举，普通聊天即使正确分类，也可能因不适用字段而被拒绝。原始模型 JSON 没有记录，无法确认实际是哪一个字段或其取值。

## 修改
`src/chatbi_dialogue_v6.py` 中的 `validate_proposal()` 按意图校验：chat/clarify/unsupported 仅消费有效 message；definition 校验指标，recall/chart 校验历史引用及相关字段，chart 仍要求明确的约束列表；query/analysis/rank 保持原有严格执行参数检查，不猜测缺失值。非取数路由中的无关字段不能触发查询或写入成功业务状态。Prompt 明确各类 JSON 契约并提供聊天示例。校验失败提示不再默认要求比较对象/期间，日志区分取数枚举字段。已保存的 semantic-dialogue-1 业务状态可以恢复，不需要删除历史。

## 验证
新增 `evaluation/test_v611_intent_contract.py` 26/26 离线断言通过；包括问候、自我介绍、缺失/null/无关枚举、非取数零 SQL、旧版状态恢复、非法取数参数及无效证据复用的拦截。原语义测试 32/32。11 个脚本中 10 个正常结束，`test_v605.py` 因缺少 SQLGlot 未运行成功；其他脚本也可能跳过依赖检查。完整日志见 `release/v611_intent_contract_test_log.txt`。所有模型输出测试为模拟，非真实 DeepSeek 准确率；未连接 MySQL，未运行 Streamlit。

## 安装验收
停止 Streamlit、备份项目，覆盖累积补丁至根目录，保留 .env、数据库和历史会话。运行：

```powershell
python -B -X utf8 evaluation/test_v611_intent_contract.py
python -m streamlit run app_v6.py --server.port 8506
```

确认侧栏 `V6.1.1 · semantic-dialogue-2`。新建会话，依次输入：你好、你是谁、2018年第二季度配送时长、在当年排第几、你刚才查的是什么、把刚才的数据画成图。前两条目标 route=chat、sql_executions=0；数据查询和排名须在本地实际验证。若仍失败，导出会话 JSON。此版本只修正意图校验契约，不能保证真实模型任意语义分类正确。
