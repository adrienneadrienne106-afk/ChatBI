# ChatBI Agent

面向 Olist 巴西电商数据的智能分析工作台。用中文提出经营问题、连续追问，再从回答里的数字回到指标定义、实际执行的 SQL 和查询结果。

例如，先问「2018 年 4 月到 6 月，每个月有多少笔订单？」，再问「这三个月合计多少笔？」。可以在**执行追溯**里检查第二轮采用的月份和指标，在**经营看板**里选择相同期间核对订单量。

[本地启动与公网演示](docs/deployment.md) · [历史评测数据](evaluation/runs/) · [版本演进](release/README.md)

## 工作台能做什么

| 页面 | 可以查看或执行的操作 | 数据来源 |
| --- | --- | --- |
| 智能问数 | 在同一会话内追问，查看回答、数据表和图表 | Agent 读取会话历史并调用查询工具 |
| 经营看板 | 按月份查看销售额、订单量、购买用户数、客单价及地区与品类排名 | MySQL 参数化只读查询 |
| 指标知识库 | 查找 25 项业务指标的定义、计算口径、关联表及示例问题 | [指标字典](knowledge/metrics.json) |
| 分析报告 | 重看已保存的回答、事实依据及结论核验状态 | 会话库里的历史轮次 |
| 效果评测 | 对照实验配置，比较证据匹配率、检索召回率、Token 和耗时 | 随仓库发布的实验汇总 |
| 执行追溯 | 检查一次问数实际使用的检索上下文、工具、SQL 和核验记录 | 该轮次保存的执行事件 |

## 一次问数如何得到答案

```mermaid
flowchart TD
    UI["React 工作台 · 对话 / 看板 / 评测"] --> API["FastAPI · 同源 API 与演示访问控制"]
    API -->|"问题与会话历史"| AG["MainAgent · 理解追问与选择工具"]
    KB["指标定义、表关系与 SQL 示例"] --> RAG["知识检索 · Top-5 上下文"]
    RAG --> AG
    AG <-->|"模型调用"| LLM["DeepSeek"]
    AG --> Q["指标 SQL 编译 / 模型生成与校验"]
    Q --> DB[("MySQL · Olist 只读账户")]
    DB --> EV["查询证据与 Fact Bank"]
    EV --> REP["结构化结论、契约核验与报告"]
    REP --> S[("SQLite · 会话、报告与追溯")]
    S --> API
    API -->|"执行状态与已保存结果"| UI
    API -->|"看板查询"| DASH["固定指标聚合"]
    DASH --> DB
    API -->|"读取历史评测"| HIST["冻结的 JSON / CSV 汇总"]
```

当前 Web 入口使用 **V6.5.4** 业务引擎。标准指标优先由编译器生成 SQL；报告中的事实 ID 用来定位支持结论的数据。前端通过 NDJSON 接收受理、运行心跳和保存事件，随后读取该轮结果。实现入口见 [FastAPI 路由](web_api/app.py)、[主 Agent](src/chatbi_main_agent.py)、[SQL 编译器](src/chatbi_sql_compiler.py) 和 [Fact Bank](src/chatbi_fact_bank.py)。

## 从源码启动

以下命令适用于 Windows PowerShell，建议使用 Python 3.12 和 Node.js 22.12+。在两个依赖安装步骤完成后，由 FastAPI 同时提供页面和 API。

```powershell
git clone https://github.com/adrienneadrienne106-afk/ChatBI-Agent.git
cd ChatBI-Agent
py -3.12 -m venv .venv-web
.\.venv-web\Scripts\python -m pip install -r requirements-web.txt
npm --prefix web ci
npm --prefix web run build
.\.venv-web\Scripts\python -m uvicorn web_api.app:app --host 127.0.0.1 --port 8765 --workers 1 --no-proxy-headers
```

打开[本机工作台](http://127.0.0.1:8765/)。首次启动可以先浏览指标知识库和效果评测。经营看板需要已导入 Olist 数据的 MySQL；实时问数还需要服务端 DeepSeek 密钥。报告和执行追溯会随着本机保存的轮次出现。数据准备、环境变量、Streamlit 备用入口和 Cloudflare 演示配置见[部署指南](docs/deployment.md)。

## 历史实验怎么读

**V6.5.2 · E2** 在相同任务集上比较了 6 种配置，共记录 1,080 次运行。下表选取其中两组。「数值证据匹配」按每组 159 个适用样本计算；Token 和耗时是每组全部 180 次运行的均值。

| SQL 路径与指标上下文 | 数值证据匹配 | 平均 Token | 平均耗时 |
| --- | ---: | ---: | ---: |
| M1 · 模型优先，全量上下文 | 145 / 159（91.19%） | 26,022 | 4.54 秒 |
| M5 · 编译器优先，Top-5 | 153 / 159（96.23%） | 12,975 | 2.23 秒 |

E2 使用自动证据匹配，报告记录的人工复核数为 0。V6.5.4 工作台展示这些历史结果；当前版本的端到端回答准确率仍待独立评测。[六组完整结果](evaluation/runs/benchmark_20261128_225011_925637/summary.json) · [实验配置与参考答案来源](evaluation/runs/benchmark_20261128_225011_925637/manifest.json)

- **V6.3 · 指标检索**。在 60 个带相关性标注的问题上，BM25 的 Recall@5 为 97.50%，稠密检索为 95.83%。该指标衡量前五个候选对相关指标的覆盖。[检索汇总](evaluation/runs/retrieval_20261128_194049_010679/summary.json)
- **E4 · 主回答复核**。四组各 36 条记录，分别检查底层事实、派生值、回答完整性与数值错误。这是对指定样本的非盲辅助复核。[评分口径](ChatBI_E4_final_audit/README.md) · [分组结果](ChatBI_E4_final_audit/summary.csv)

## 阅读源码

| 想了解什么 | 从哪里开始 |
| --- | --- |
| 页面、图表、同源请求 | [React / TypeScript 前端](web/src/) |
| 请求鉴权、额度、数据接口 | [FastAPI 服务](web_api/) |
| 对话状态、指标检索、SQL 和事实核验 | [Python 业务模块](src/) |
| 数据表与指标口径 | [数据库导入与质量检查](database/) · [业务知识库](knowledge/) |
| 接口回归、实验脚本与审计依据 | [Web 测试](tests_web/) · [评测目录](evaluation/) · [E2 审计](ChatBI_E2_audit/) |
| 历史入口与补丁说明 | [版本索引](release/README.md) · [Streamlit 备用入口](app_agent_lab.py) |
