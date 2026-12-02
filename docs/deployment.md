# 运行与部署

[返回项目首页](../README.md)

以下命令均在克隆后的仓库根目录执行，使用首页创建的 Python 虚拟环境。前端构建产物位于 `web/dist/`，由 FastAPI 同源托管。

## 按需准备数据

| 要体验的功能 | 需要准备 |
| --- | --- |
| 指标字典、历史评测 | 仓库内的 `knowledge/`、两份实验运行汇总和 E4 汇总 CSV |
| 经营看板 | 本地 MySQL 8 的 `olist` 数据库、只读账号和服务器端数据库密码 |
| 智能问数、连续追问 | 上述数据库、DeepSeek API Key、可写的会话目录 |
| 报告与执行追溯 | 在当前会话库中至少保存一轮问数 |
| 本地稠密检索 | 准备模型权重和索引，检索模式以该轮追溯为准。[构建说明](../release/README_V63_HYBRID_RAG.md) |

已有 Olist 库时，确认 `chatbi_reader` 可通过 `127.0.0.1:3306` 读取 `olist`。从零准备时，将 [Olist 数据集](https://www.kaggle.com/datasets/olistbr/brazilian-ecommerce) 中的九个 CSV 放入 `data/raw/`，按[导入脚本里的表映射](../database/import_data.py)核对文件名。先准备独立的空库 `olist`，在虚拟环境中安装 `sqlalchemy`，再运行导入脚本。脚本提示输入本机 MySQL 管理密码，按表依次写入，遇到同名表会停止。中途失败时先核对已写入的表。应用运行时使用另行授权的只读账号。

在项目根目录创建私有 `.env`，填入自己的值后启动后端。进程环境中的设置优先。模型权重、原始 CSV、会话库及逐轮实验日志需要在运行环境中单独准备。

```dotenv
CHATBI_DB_PASSWORD=<chatbi_reader 的密码>
DEEPSEEK_API_KEY=<服务端 API Key>
```

可用 `DEEPSEEK_MODEL` 指定账号可调用的模型，代码默认值为 `deepseek-flash`。模型会收到用户的问题和分析所需上下文。修改配置后重启服务。

## 本地运行与开发

完成[首页的依赖安装和构建](../README.md)后，使用单个 worker 启动。会话库所在目录需要写权限。

```powershell
.\.venv-web\Scripts\python -m uvicorn web_api.app:app --host 127.0.0.1 --port 8765 --workers 1 --no-proxy-headers
```

- **查看成品**。打开[工作台](http://127.0.0.1:8765/) 或[接口文档](http://127.0.0.1:8765/docs)。看板可选择的完整经营月份为 2017-01 至 2018-08。
- **开发前端**。保留后端进程，另开终端运行 `npm --prefix web run dev`，打开 Vite 打印的地址。`/api` 由 Vite 代理到本机 8765。发布前运行 `npm --prefix web run build` 并重启 FastAPI。
- **使用 Streamlit**。在已安装 Streamlit 的业务环境中运行 `python -m streamlit run app_agent_lab.py --server.port 8507`。默认与本地 Web 入口共用 `data/chatbi_main_agent_lab.sqlite3`。

## Cloudflare Quick Tunnel 演示

1. 在独立终端运行以下命令，并记下 cloudflared 分配的 HTTPS 地址。
2. 把该来源、代理地址和访问码写入服务端 `.env`，重启 FastAPI。隧道域名轮换时更新来源并重启服务。
3. 在浏览器打开隧道地址并输入访问码。演示模式下，本机入口也要求登录。通过认证的访客共享演示会话、报告和追溯。

```powershell
cloudflared tunnel --url http://127.0.0.1:8765 --http-host-header "127.0.0.1:8765" --protocol http2
```

| 服务端变量 | 配置 |
| --- | --- |
| `CHATBI_WEB_PUBLIC_ORIGINS` | 精确的 HTTPS 来源，例如 `https://your-assigned-name.trycloudflare.com`。多个来源用逗号分隔。 |
| `CHATBI_WEB_TRUSTED_PROXIES` | 可信直连代理 IP。本机 cloudflared 填 `127.0.0.1`。 |
| `CHATBI_DEMO_ACCESS_CODE` | 至少 16 个字符。可在本机运行 `python -c "import secrets; print(secrets.token_urlsafe(24))"` 生成。 |
| `CHATBI_WEB_TURNS_PER_HOUR` | 所有访客共享的每个 UTC 自然小时问数轮数，默认 12。 |
| `CHATBI_WEB_MODEL_CALLS_PER_DAY` | 所有会话共享的每个 UTC 日模型 HTTP 请求数，默认 120。已发送的失败请求也计入限额。 |
| `CHATBI_WEB_QUOTA_DB` | 配额计数默认保存在 `data/chatbi_web_limits.sqlite3`，重启后保留。 |
| `CHATBI_WEB_SESSION_DB` | 演示会话库默认是 `data/chatbi_web_demo.sqlite3`，可指定独立可写路径。 |

出现「仅接受同源工作台请求」时，逐项核对浏览器地址栏的来源、白名单里的协议与端口，以及实际 TCP 对端是否为可信代理。使用 `--no-proxy-headers` 让应用自行判断代理头；cloudflared 覆写 Host 时，写请求通过白名单内的 Origin 或同源 Referer 校验。前端始终请求相对路径 `/api/`。[访问控制实现](../web_api/access.py)

## 接口与验证

| 请求 | 用途 |
| --- | --- |
| `GET /api/status` | 返回引擎版本和配置项是否已设置；MySQL 连通性可用看板实际查询验证。 |
| `GET /api/metrics`、`GET /api/evaluations` | 读取指标字典和归档评测。 |
| `GET /api/dashboard?start=2018-04&end=2018-06` | 按起止月份查询经营看板。 |
| `GET /api/sessions`、`POST /api/sessions` | 列出或创建会话。 |
| `GET /api/sessions/{sid}/turns`、`POST /api/sessions/{sid}/turns` | 读历史或提交 `{"question":"2018 年 4 月的订单量是多少？"}`。 |
| `GET /api/reports`、`GET /api/reports/{tid}` | 读取报告列表、单轮报告与追溯。 |

问数接口按行返回 NDJSON。收到 `accepted` 后可记录轮次 ID，`running` 表示后台仍在执行，`saved` 表示结果已落库。客户端中途断开后可重新读取会话。反向代理需要关闭响应缓冲，并为长查询预留读取超时。

```powershell
.\.venv-web\Scripts\python -B -m unittest discover -s tests_web -v
```

Web 回归使用临时 SQLite 和受控模型替身。验证真实通路时，在同一会话内询问一个月份的订单量、继续追问另一月份，再对照相同月份的看板、已保存报告及执行 SQL。涉及原始 JSONL 的历史回放需另行提供对应日志。
