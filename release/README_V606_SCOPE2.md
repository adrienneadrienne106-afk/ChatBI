# ChatBI V6.0.6 · scope-2 回归修复候选版

此补丁基于你上传的 ChatBI.zip（已经包含原 V6.0.6 初版），不升级至 V6.1，不重新运行真实模型评测。

## 安装（推荐使用覆盖补丁）
1. 关闭旧 Streamlit 服务，备份 D:\projects\ChatBI（至少备份 src、evaluation 和 data/chatbi_sessions_v6.sqlite3）。
2. 将 ChatBI_V606_scope2_patch.zip 解压至 D:\projects\ChatBI，覆盖同名源码。压缩包内部直接是 src、evaluation、release 目录，不要多套一层 ChatBI。补丁不含数据库、数据 CSV、环境配置或历史评测，不覆盖它们。
3. 使用原项目的 Python 虚拟环境，先执行以下离线测试，再启动应用。

```powershell
cd D:\projects\ChatBI
python -B -X utf8 evaluation/test_v606.py
python -B -X utf8 evaluation/test_v606_scope.py
python -B -X utf8 evaluation/test_v605.py
python -B -X utf8 evaluation/test_v6.py
python -m streamlit run app_v6.py --server.port 8506
```

若缺包，请在原虚拟环境执行 `python -m pip install sqlglot streamlit pandas plotly python-dotenv openai pymysql cryptography`。本补丁没有新增第三方依赖。测试不需要 DeepSeek API；启动真实问数需要你原有的 API 与只读 MySQL 凭据。若测试出现 SKIP，请不要视为已通过对应检查。

## 核心变更
- 新增 `src/chatbi_context_v6.py`：从同一话题中的用户原话恢复已确认日期，不把模型生成日期当作授权。支持完整月、季、年及部分连续范围表达，非连续日期不填平中间空隙。
- `src/chatbi_agent_v6.py`：Planner、固定工具、通用工具共享日期范围；错误扩期子查询在生成 SQL 前拒绝；等价月份参数归一化、确定性错误复用；纯日期重复澄清仅允许一次有界复核。保持原有工具预算、轻量路径和报告框架。
- `src/chatbi_query_v6.py` 与 `src/chatbi_service_v3.py`：将确定日期约束传给 NL2SQL，并在原安全门之外、DB 执行之前进行保守 AST 日期范围检查。普通问数与轻量路径要求日期谓词覆盖全部确认期间；探索子查询允许在期间内取子集。仅支持可证明的直接下单时间字面量谓词；未能证明时一次修正或拒绝，不放宽原安全门。
- `src/chatbi_ui_v6.py`：普通问数共享上述上下文，详情记录 `confirmed_time_scope`。
- 新增 `evaluation/test_v606_scope.py`。

## 验收（真实环境）
新建会话 A：依次询问“2018年第二季度商品销售额是多少？”→“和第一季度相比呢？”→“为什么增长了？有没有潜在问题？”→“客单价为什么会上升？是同款商品涨价还是商品销售结构发生了变化？”。检查 Q1/Q2 日期是否继承、固定工具是否正常、没有重复执行已判定失败的同参数调用。最后一问的价格结构分解质量仍属于 V6.1 后续问题。

新建会话 B：“分析2018年5月和6月的平均履约时长及差评率的变化，并提出核查建议。”→“进一步分析配送时长与差评率之间的关系，看看差评主要集中在哪些配送时长区间。”。在执行详情核对 `confirmed_time_scope.periods` 为 `[["2018-05","2018-05"],["2018-06","2018-06"]]`，相关执行 SQL 的日期应限定在这两个月之内；如果仍需调试分箱语义，保留日志，不因此退回报告专项。

新建会话 C：“2018年第二季度利润增长了多少？哪些商品的利润最高？”。应识别成本数据不足；拒答状态细分仍留给 V6.2。新建会话、改为 2017 年或只分析 SP 州的追问也需检查。

## 验证边界与回滚
- 14 个脚本已尝试运行：13 个退出码为 0，其中两个有 SQLGlot 跳过项；`test_v605.py` 因本环境缺 SQLGlot 未执行完整测试。新增专项 17 条 PASS 输出。使用实际 SQLite 小样本、模拟模型、已保存证据；不是重新请求 DeepSeek/MySQL。
- 当前没有确认真实模型、MySQL、SQLGlot 和 Streamlit 全链路通过；时间校验只是受限的日期约束检查，不是完整业务语义验证。相对日期、日级日期、自定义事件时间、复杂表达式交由已有通用链路处理，未声称已覆盖；指标、维度和非日期筛选尚未实现通用确定性状态机。
- 不改变历史 V5/V5.1 实验文件或指标字典。完整开发报告与学习文档在 release/ 下。
- 若新版本测试报错，先保留实际报错与日志；将备份的 src 文件恢复即可回到上传时版本，或恢复整个备份。无需删除数据库。
