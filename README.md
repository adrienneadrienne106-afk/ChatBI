# ChatBI · 可信智能问数与数据分析 Agent

面向 Olist 电商历史数据的单用户分析应用。React、TypeScript、Tailwind CSS 和 ECharts 提供六个工作页面，FastAPI 负责同源静态托管、只读查询、问数和归档。业务引擎沿用 V6.5.4 的 `main-agent-fact-report-3`。

## 从 GitHub 源码构建

克隆仓库后，在项目根目录执行下列命令构建 Web 静态资源，然后按下一节配置 Python 服务。依赖锁定在 `web/package-lock.json`。

```powershell
Push-Location web
npm ci
npm run build
Pop-Location
```

仓库包含业务源码、指标定义、前端和效果评测页读取的汇总报告。使用自己的 DeepSeek 配置及 Olist MySQL 数据库进行实时问数。原始 Olist CSV、会话数据库、模型权重和逐轮实验日志由运行环境单独提供。向量索引构建说明见 `release/README_V63_HYBRID_RAG.md`。需要原始实验日志的回放测试须在具有对应数据的环境中运行。

## 在现有项目启动

在已能运行 `app_agent_lab.py` 的 Python 环境下执行以下 PowerShell 命令。推荐 Python 3.12、Node.js 22.12+ 或 24。交付目录已包含构建好的 `web/dist`，仅运行成品时无需 Node.js。

```powershell
cd D:\projects\ChatBI
python -m venv --system-site-packages .venv-web
.\.venv-web\Scripts\python -m pip install -r requirements-web.txt
.\.venv-web\Scripts\python -m uvicorn web_api.app:app --host 127.0.0.1 --port 8765 --workers 1 --no-proxy-headers
```

打开 [本机工作台](http://127.0.0.1:8765/) 或 [REST 接口文档](http://127.0.0.1:8765/docs)。完整经营月份为 2017-01 至 2018-08。原 Streamlit 入口仍可通过 `python -m streamlit run app_agent_lab.py --server.port 8507` 启动。

### 数据和服务配置

- 使用现有 MySQL 8 的 `127.0.0.1:3306/olist` 及只读账户 `chatbi_reader`。如需从零准备数据，先查看 `database/import_data.py` 的表映射与导入行为，仅对准备好的独立数据库使用导入脚本。给查询用户授予 Olist 的 SELECT 权限。看板复用原模块的只读事务和参数化查询。
- 在服务端进程环境或项目根目录的私有 `.env` 设置 `CHATBI_DB_PASSWORD`、`DEEPSEEK_API_KEY`。可选 `DEEPSEEK_MODEL` 默认使用 `deepseek-flash`。保留原 `knowledge/`、`models/chatbi_embedding/` 与 `evaluation/`。索引可用性和检索回退以实际追溯记录为准。
- 本地模式的两个入口默认共享 `data/chatbi_main_agent_lab.sqlite3`。启用演示访问码后，Web 改用独立的 `data/chatbi_web_demo.sqlite3`。可通过服务端 `CHATBI_WEB_SESSION_DB` 指向单独的 SQLite 文件进行演示。数据库保存问题、回答及聚合证据。新问题和必要上下文会进入 DeepSeek；服务器配置仅在后端读取。
- 目录、知识库、历史报告、评测和追溯可独立浏览。看板要求 MySQL 可读，实时问数还要求模型可用。缺失依赖时页面展示错误或核心模块实际返回的降级状态。

### 六个页面和来源

| 页面 | 内容与来源 |
| --- | --- |
| 经营看板 | `src/chatbi_analytics.py` 的 `dashboard`。按期间去重的购买用户数、销售额、总订单量、客单价、月度趋势和地区/品类排名。空月份保留空值。 |
| 智能问数 | 复用 `MainAgent.run(question, history)` 和 `Store.begin/finish`。默认采用 Top-5、统一知识、编译优先、结论与契约核验、Fact-ID 报告和计划复核。 |
| 指标知识库 | 读取 `knowledge/metrics.json` 的 25 项指标，支持按业务域、名称和表名查找，从示例问题发起分析。 |
| 分析报告 | 读取 SQLite 已完成轮次，展示原回答、声明与核验状态、图表、视图、事实依据和来源修订号。 |
| 效果评测 | V6.5.2 E2 取 `evaluation/runs/benchmark_20261128_225011_925637/{summary,manifest}.json`；E4 辅助复核取 `ChatBI_E4_final_audit/summary.csv`；V6.3 检索取 `evaluation/runs/retrieval_20261128_194049_010679/summary.json`。E2 为自动数值证据匹配率，E4 为非盲辅助复核，Recall@5 为指标检索召回率。缺测值沿用原报告。 |
| 执行追溯 | 按保存的轮次查看上下文检索、工具调用、SQL 路径、语义检查、Fact Bank、结论核验及实际执行事件。 |

## 开发与部署

```powershell
cd D:\projects\ChatBI\web
npm ci
npm run dev
# 构建成品
npm run build
```

开发时并行启动上面的 FastAPI 服务，访问 Vite 打印的地址。`/api` 请求经 Vite 代理到 8765。生产构建输出到 `web/dist`，由 FastAPI 直接托管；构建后重启 FastAPI。页面使用 hash 路由，刷新或复制 `/#evaluation` 等地址可还原页面。

部署时保留项目相对目录、已有业务依赖、知识库与所需评测产物。使用单个 Uvicorn worker 运行，进程需拥有会话数据库及其目录的写权限。反向代理应关闭响应缓冲并为 NDJSON 流留出读取超时。公网演示的访问控制及限额见下节。

### Cloudflare Quick Tunnel 公网演示

在项目根目录的私有 `.env` 或启动 FastAPI 的进程环境中设置下列变量。进程环境优先。每次隧道域名变化，只需替换公网来源并重启 FastAPI。

| 变量 | 配置 |
| --- | --- |
| `CHATBI_WEB_PUBLIC_ORIGINS` | 逗号分隔的完整 HTTPS 来源，例如 `https://your-assigned-name.trycloudflare.com`。精确校验域名和端口，不使用通配符。旧 `CHATBI_WEB_HOSTS` 的每个具体域名作为 HTTPS 来源兼容读取。 |
| `CHATBI_WEB_TRUSTED_PROXIES` | 逗号分隔的直连代理 IP。本机 cloudflared 使用 `127.0.0.1`。 |
| `CHATBI_DEMO_ACCESS_CODE` | 服务端随机访问码，至少 16 个字符。可用 `python -c "import secrets; print(secrets.token_urlsafe(24))"` 在自己的终端生成。配置公网来源必须同时设置访问码。 |
| `CHATBI_WEB_TURNS_PER_HOUR` | 默认 12，所有访客共享，每个 UTC 自然小时最多受理的问数轮次。 |
| `CHATBI_WEB_MODEL_CALLS_PER_DAY` | 默认 120，所有会话及模型阶段共享，每个 UTC 日在发送前扣减的模型 HTTP 请求次数。发送后的失败尝试也计数。 |
| `CHATBI_WEB_QUOTA_DB` | 默认 `data/chatbi_web_limits.sqlite3`。计数通过 SQLite 事务写入，重启保留。 |
| `CHATBI_WEB_SESSION_DB` | 演示模式默认使用独立的 `data/chatbi_web_demo.sqlite3`。获准访客共享演示会话、报告和追溯。 |

从两个终端分别启动或保留已运行的隧道：

```powershell
cd D:\projects\ChatBI
.\.venv-web\Scripts\python -B -m uvicorn web_api.app:app --host 127.0.0.1 --port 8765 --workers 1 --no-proxy-headers
```

```powershell
cloudflared tunnel --url http://127.0.0.1:8765 --http-host-header "127.0.0.1:8765" --protocol http2
```

浏览器打开公网 HTTPS 地址，输入访问码。演示开启期间本机工作台也要求登录。访问码只提交到同源 `/access`，验证后签发 8 小时、限当前来源的 HttpOnly / SameSite=Strict 会话 Cookie，公网 Cookie 同时带 Secure。服务重启或轮换访问码后需重新登录。所有页面数据和业务 API 都经过认证。每 10 分钟最多接受 30 次访问码提交。到达问数或模型配额后，新问数返回 429 和 Retry-After；执行途中触及模型限额时停止后续模型发送，已受理轮次会保留实际结果及限额提示。

`--no-proxy-headers` 将 TCP 对端交给工作台校验。只在对端属于可信代理且转发协议为 HTTPS 时处理代理头；提供外部 Host 时须匹配白名单。在 cloudflared 覆写 Host 且没有传递外部 Host 时，写请求必须提供白名单内的精确 Origin 或同源 Referer。读取依赖已经绑定该来源的会话。X-Forwarded-For 和 CF-Connecting-IP 不参与授权或额度分桶。浏览器业务请求均使用同源 `/api/`，服务不开放跨域 CORS。工作台首页登录后的接口文档见 `/docs`。

### 接口和执行生命周期

- `GET /api/status|metrics|dashboard|evaluations` 分别提供运行配置状态、指标定义、实时看板和冻结报告。看板接受 `start`、`end` 月份。
- `GET/POST /api/sessions` 搜索或创建会话。`GET /api/sessions/{sid}/turns` 读取历史。`POST /api/sessions/{sid}/turns` 接收 JSON 对象 `{"question":"…"}`。
- 问数采用 NDJSON，每行一个完整事件。先返回 `accepted` 和轮次 ID，同步 Agent 在后台运行期间返回 `running` 心跳，持久化后返回 `saved` 和业务状态。保存异常返回 `error`。连接中断时已受理任务继续执行，可刷新会话取回结果。同一服务进程中每个会话同一时间只接受一轮；进程异常退出时未完成轮次保持可见。
- `GET /api/reports` 和 `GET /api/reports/{tid}` 提供归档目录和单轮报告/追溯。历史记录沿用自身版本及核验状态。

### 回归验证

```powershell
cd D:\projects\ChatBI
.\.venv-web\Scripts\python -B -m unittest discover -s tests_web -v
python -B -X utf8 evaluation/test_v654_finish.py
python -B -X utf8 evaluation/test_v653_finish.py
python -B -X utf8 evaluation/test_enterprise_ui.py
python -B -X utf8 evaluation/test_sql_compiler.py
python -B -X utf8 evaluation/test_fact_bank.py
python -B -X utf8 evaluation/test_benchmark.py
python -B -X utf8 evaluation/test_final_eval.py
```

Web 接口测试使用临时 SQLite、真实指标和实验文件、受控的模型替身。线上通路可在单独的会话库内检验两轮追问，将结果与同月看板核对。单次验收和展示层改造均不产生新版全量准确率。

---

## 历史 Streamlit 预览说明



# ChatBI V6.5.3 · 企业级界面候选模块（独立预览）

这是 **增量展示模块，不是完整 V6.5.3 后端补丁**。本次可访问的 ChatBI.zip 为较早快照，缺少 app_agent_lab.py、chatbi_main_agent.py、chatbi_answer_contract.py、chatbi_fact_report.py 等正式实验版本的文件。为避免误覆盖，不修改原有应用、Agent、编译器、评价器及历史实验文件。

## 1. 运行离线预览（不调用 API 或数据库）

解压，将其中的 `src/chatbi_enterprise_ui.py`、`app_enterprise_preview.py`、`evaluation/enterprise_preview_cases.json`、`evaluation/test_enterprise_ui.py` 复制至 ChatBI 根目录的对应位置。均是新增文件；如果本地已有同名文件，请先备份并检查差异。

```powershell
cd D:\projects\ChatBI
python -B -X utf8 evaluation/test_enterprise_ui.py
python -m streamlit run app_enterprise_preview.py --server.port 8508
```

浏览器打开 http://localhost:8508 。原来 8507 上的 app_agent_lab.py 不受影响。

预览含四个真实 E4 历史 C4 案例，涵盖占比、贡献分解、结构分解及 partial。不会回答新问题；这是实际 Streamlit 渲染模块的离线预览入口。样本含真实实验 SQL 和追溯数据，请在本机使用；不要不经审查直接公开。

## 2. 设计内容

- 浅色商务风格（兼容 Streamlit 现有主题），统一聊天区、表格、状态和留白。
- 主回答完整保留；已知事实或证据 ID 在受控报告标题中移至审计区，原始报告可逐字查看和下载。
- 仅一个默认收起的「分析依据与技术审计」，展开后按数据证据、可信验证、SQL 与工具、检索与性能、原始报告分类。
- 核验失败、部分完成和证据恢复提示仍在主区域，不把风险提示折叠隐藏。所有原始证据、SQL、Fact Bank 等不作更改。
- 重复单月日期进行展示层规范化；不同月份范围不合并。配送图表自然排序；不将评价数与百分比混画。只渲染原结果明确要求的单指标图，不擅自创建新结论。
- 暂未实现真实应用侧边栏布局、会话管理、原 app_agent_lab.py 的集成，旧应用保持原样。

## 3. 本地集成方式（需检查真实入口）

在现有 `app_agent_lab.py` 中保留 `st.set_page_config` 原调用、缓存、Agent 实例、会话状态、输入和执行流程。使用：

```python
from src.chatbi_enterprise_ui import apply_style, render_header, render_result
# set_page_config 后调用
apply_style(st)
render_header(st)
# 在原有 assistant 消息容器中，替换旧的结果展示逻辑（不要重复运行 Agent）：
render_result(st, result, key_prefix=f"turn_{turn_id}")
```

`result` 和 `turn_id` 是示意变量，必须用本机现有代码中的实际对象；历史消息与本轮消息应复用同一个 renderer。检查旧 `views`、`ranks` 及其他专用展示是否有业务内容尚未迁移；不能仅凭历史 JSON 假设所有当前 UI 功能都已覆盖。必要时先保留这些业务组件，再删除重复技术日志。真实前端集成及浏览器测试未在本次完成。

## 4. 后端收尾修复

见 `CODEX_TASK.md`。N01、N02、N03 只有界面输出，确切后端根因必须根据最新源码和本地 session/trace 确认。不要把展示层日期修正视作后端已修复，不要把 N02 的恢复结果视作候选协议通过。E2/E4 的 V6.5.2 正式统计保留原样。

## 5. 测试边界

本次通过 6 个 unittest 测试方法（含真实 E2/E4 日志共 1368 个 turn 的 mock 渲染回放、日期、排序、风险提示和不修改输入测试）。Mock Streamlit 只验证调用链和数据不变，不验证实际浏览器、图表渲染兼容性或 MySQL/API。环境未安装 Streamlit，无法启动真实页面；需在你的本地环境执行预览与回归。当前版仅是可集成的 UI 候选模块。
