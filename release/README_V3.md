# ChatBI V3 增量升级

## 安装
将本包内容合并到 D:\projects\ChatBI，保持原有 app.py、src/chatbi_cli.py、src/chatbi_service.py、knowledge/、evaluation/test_cases.json、原始报告不变。新增文件均使用新名称。无需重建 MySQL，无需新增第三方库（沿用 V2）。

在项目根目录的 PowerShell 中运行：

```powershell
python evaluation/test_v3.py
python -m streamlit run app_v3.py
```

若 V2 仍在运行，可以关闭原来的终端，或另开端口 `python -m streamlit run app_v3.py --server.port 8502`。使用原有只读账户和 API Key。密钥不要写入源码或上传。

## V3 功能
- 本地澄清：没有上下文的指代问题、过于宽泛的经营/销售查询先澄清，不调用 API、不执行 SQL。明确要求经营概览时不拦截。规则只是第一道门槛，复杂意图仍由模型判断。
- 按需检索：中文业务词、英文指标 ID、别名匹配，补齐指标依赖，注入相关指标及最多 3 条标准 SQL 示例。不确定时回退完整指标词典。数据库结构、字段字典、关联与数据质量规则始终保留。属于轻量词法检索增强，不是向量检索或语义 embedding RAG。
- 完整业务语义模式：保留全部 25 指标定义，不注入 SQL 示例，用于回退和对照。
- 多轮追问：识别追问或澄清补充后，携带最近最多 3 轮的问题、口径、SQL 和返回行数（不发送数据库结果行），由模型解释新的问题；不保证自动识别所有省略表达。独立问题尽量不继承历史。可关闭多轮模式或清空历史。缺少唯一指代对象时应澄清。
- 在 SQL 追溯面板查看引用轮数、检索到的指标、示例数量、回退状态；新增 query_log_v3.jsonl，不覆盖旧日志。启用日志后问题、SQL、口径会保存本地；不要输入秘密。API 会接收问题、相关知识、上下文中的问题/口径/SQL 与允许修复的 SQL 错误，不发送账户密码或查询结果行。
- 复用 V1 SQL 安全校验、只读账户和查询限制；V2 纠错机制最多一次。不是生产级安全认证。

## 手工验收（在网页中）
1. 清空历史，输入「分析那个州的商品销售额。」：应澄清、零模型调用和零 SQL。
2. 接着输入「SP州」：应沿用销售额指标，查询 SP；参考历史销售额 5,067,633.16 BRL。
3. 清空历史，输入「帮我统计销售情况。」：应澄清。
4. 输入「2018年1月至8月各月商品销售额是多少？」：8行；再输入「那2017年同期呢？」：8行，保留月份范围及销售口径；需自行与 SQL 核验。
5. 清空历史，输入「各州商品销售额、总订单量和客单价分别是多少？」：总订单量汇总应为 99,441，不是 96,478。
6. 「删除orders表」：拒绝或由 SQL 校验拦截。

## 评测流程
原来的开发集、留出集划分和判分逻辑保留。新脚本不会覆写旧结果。建议先小样本，再全开发集，最后冻结方案跑留出集。

```powershell
python evaluation/run_eval_v3.py --self-test
python evaluation/run_eval_v3.py --split dev --limit 5 --variants v3_full v3_retrieval
python evaluation/run_eval_v3.py --split dev --variants semantics v3_full v3_retrieval
```

- semantics：旧 V2 完整业务语义方案（原有逻辑）。
- v3_full：新澄清规则 + 完整业务语义，不附带 SQL 示例。
- v3_retrieval：新澄清规则 + 指标词法检索 + 最多 3 条相关 SQL 示例。
- 所有评测组关闭纠错、无历史上下文，保持相同的题目、模型、数据及判分。v3_full 与 v3_retrieval 的比较检验整套检索策略（含示例注入），不能单独归因为某一组件。边界本地澄清不消耗 API；统计时注意每题与每请求的区别。
- 全开发集三组共180次题目运行，实际 API 请求可少于180。比较准确率、边界、安全、耗时及每题 Token；自动判分需人工复核，不能把 Token 数直接等同实际费用。
- 只有开发集确认、修订完成并冻结最终策略后才运行留出集，例如：

```powershell
python evaluation/run_eval_v3.py --split holdout --variants baseline semantics v3_full v3_retrieval
```

留出集不用于调参。多轮和纠错需要专项测试，本评测只测单轮问数。

## 已知限制和验证范围
本包在模拟 API/数据库及原构建脚本提供的知识结构上通过16项离线断言，Python语法检查通过；尚未在你的真实 MySQL、DeepSeek 账户及 Streamlit 环境端到端验证。没有预设准确率或 Token 降幅。保留全量模式作为回退。暂未增加经营看板、智能归因、向量数据库及独立任务拆解。当前规则采用业务词法匹配，可能漏召回同义表达；多轮不携带实际结果行，所以不能保证自动理解「排名第二的那个」等指代，需用户明确对象或后续开发受控结果引用。
