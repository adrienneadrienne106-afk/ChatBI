# V6.0.6 补充补丁：普通跨期比较路由

依赖前一版 ChatBI_V606_scope2_patch.zip。只覆盖 src/chatbi_agent_v6.py、新增测试与本说明，不修改历史会话、数据库、SQL 安全门或报告。

## 已确认的代码问题
`decision()` 原来对任何含“相比/对比”等词的问题直接返回 light，导致普通问数的纯日期追问进入专用 Agent 聚合安全门。此前普通问数路径的相同问题曾成功。当前用户只提供错误提示，尚无本次被拒 SQL，无法断言其 AST 的具体问题。

## 修改
`simple_comparison_followup()` 在手动路由、深度与归因判断之后、一般比较判断之前执行。只对上一轮成功的普通查询、仅包含时间比较表达、且能解析出原期间与新期间两个确认范围的追问返回 query。复杂分析、多指标核查、明确要求深度分析仍使用原路由。不是聚合校验失败后自动降级；不删除任何校验。普通查询继续执行自身的只读 SQL 校验、业务总体检查和已确认时间范围校验。该规则并非完整的自然语言比较解析器。

## 测试
`python -B -X utf8 evaluation/test_v606_lookup_route.py`
`python -B -X utf8 evaluation/test_v606_scope.py`
`python -B -X utf8 evaluation/test_v606.py`
`python -B -X utf8 evaluation/test_v6.py`

四个脚本在当前环境正常结束；新增路由断言和模拟端到端调用通过。SQLGlot 未安装，真实 AST 测试跳过；无真实 DeepSeek/MySQL 或 Streamlit 测试。需在本地复核。

## 实际验收
关闭 Streamlit 后将本 ZIP 解压到原项目根目录并覆盖，运行上述测试后重新启动。自动分析、均衡模式，新建会话先问“2018年第二季度商品销售额是多少？”，再问“和第一季度相比呢？”。第二轮应走普通问数并返回两个季度，而非 Data Agent；仍需确认真实结果。旧失败会话的最后一轮不满足上一轮成功普通问数的条件，因此需要新会话（或重新执行首问）。如果失败，请导出该两轮 JSON，重点查看 attempts、SQL、confirmed_time_scope、error_detail。复杂聚合误拦截留待 V6.1，不关闭安全机制。
