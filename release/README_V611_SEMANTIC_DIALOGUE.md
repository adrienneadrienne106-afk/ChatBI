# ChatBI V6.1.1 · semantic-dialogue-1

## 安装
停止 Streamlit、备份项目，将累积补丁解压至项目根目录，覆盖同名文件。旧版 SQLite 会话和数据不在补丁中。运行 `python -B -X utf8 evaluation/test_v611_semantic_dialogue.py`，再运行 `python -m streamlit run app_v6.py --server.port 8506`，确认侧栏 `V6.1.1 · semantic-dialogue-1`。

## 变更
- `src/chatbi_dialogue_v6.py`：真实模型调用 `semantic_intent`，输入最近八轮原始对话、最多五个业务锚点、指标目录和快照范围。模型只返回 JSON 意图提案，不生成 SQL，不持有 DB 执行能力。Python 校验枚举、指标 ID、历史引用、显式时间冲突，构建 QuerySpec；非法响应不自动退回 NL2SQL。
- `src/chatbi_ui_v6.py`：语义入口替代旧的 UI 关键词路由。非取数对话、定义、历史证据回放、澄清/拒答不连接数据库。仅在取数/分析路由后建立只读数据库执行链。聊天和绘图仍需要一次语义模型调用。
- `src/chatbi_agent_v6.py`：接受显式传入的历史上下文（不再二次用关键词过滤）；诊断类型也可以来自 QuerySpec。
- `src/chatbi_service_v3.py`：通过标准请求校验时不再让旧的局部指代规则重复要求澄清。原有 SQL 只读、聚合、人口口径和时间检查不变。
- `evaluation/test_v611_semantic_dialogue.py`：32 项离线断言。包含模拟意图 JSON、模拟数据库排名、锚点选择、拒答、旧证据安全复用、Agent 接收历史及 SQLite 持久化等。`release/v611_semantic_dialogue_test_log.txt` 保留真实离线运行结果。

## 学习要点
语义分类和状态验证分开：LLM 擅长理解自然语言，程序对结构化的可执行参数负责。最新消息和最近成功业务状态不是一回事；失败/澄清可作为待补充请求，不覆盖成功锚点。用户的日期与指标显式修改由程序验证。SQL 安全并不证明业务语义正确。

## 本地真实验收（同一个会话）
1. 2018年第二季度配送时长
2. 在当年排第几（应保留目标 Q2，查询当年季度并由程序排名；边界季度排除）
3. 把刚才的数据画成图（应尝试复用完整历史聚合证据，SQL 执行数为 0；若证据不适合复用则澄清）
4. 这个指标是怎么算的（口径来自目录，SQL 执行数为 0）
5. 2019年呢（已确认超快照范围时预检拒答，SQL 执行数为 0）
6. 2017年呢（应保留指标，按新时间查询）
7. 你可以做哪些分析（普通对话，无 SQL）
在导出 JSON 中查看 semantic_intent、semantic_anchor、dialogue_state、semantic_events、intent_model_calls、total_model_calls_including_intent、query_spec、route 和原有 SQL 执行计数。对于 Agent，SQL 次数仍在 counters 中。上述行为是验收目标，不是已经完成的真实 API 实验。

## 已知限制
- 每次非写操作输入增加一次模型调用；没有实时测试延迟或 Token 开销。真实 DeepSeek 输出可能误分类或漏掉复杂条件；此版本没有经过独立语义准确率评测。程序校验结构和已确认日期，不等于保证任意自然语言语义正确。
- 历史窗口有限，语义解析候选锚点最多五个；复杂筛选以原话保存并委托原有路径，尚未实现通用可验证槽位编辑、复杂相对日期解析或任意排名。程序允许明确单季度年度排名；其他任务委托/澄清。时间解析仍复用保守的确定性日期语法作约束。
- 历史回放只接受标准请求的已完成、未截断、有限且公开维度/指标结果；不等同于缓存命中所有查询或复用所有 Fact Bank。图表暂用简单柱状图；无新增 SQL 编译器。普通聊天/合理拒答的自然语言为模型建议，不是数据库证明。
- 环境无 SQLGlot/Streamlit，部分真实 AST 检查被跳过，test_v605.py 未运行成功；无真实 API/MySQL，前端只进行 Python 语法检查。其余 10 个脚本正常退出。待本地验收后继续 V6.1.2 确定性 SQL 编译。
