# ChatBI V6.5.3｜企业级工作台与工程收尾

**安装基线**：用户提交的 `ChatBI_latest_source.zip`（V6.5.2）。本补丁使用其真实源码；四个新题的本机完整工具轨迹尚未提供。核心源码与实验清单中对应文件的哈希匹配，测试时使用与 E4 知识库哈希一致的知识文件。正式 E2、E4 的结果仍属于 V6.5.2，不覆盖原始实验、题库、数据库、环境配置或本地历史会话。

## 安装（推荐使用校验与备份安装器）

1. 先在原 8507/8508 Streamlit 控制台按 Ctrl+C 停止运行。
2. 将本 ZIP **解压到一个独立目录**（不要直接覆盖项目）。如果保存到 Windows 下载目录，可以运行：

```powershell
$patch = "$env:USERPROFILE\Downloads\ChatBI_V653_enterprise_release"
Expand-Archive -LiteralPath "$patch.zip" -DestinationPath $patch -Force
cd D:\projects\ChatBI
python "$patch\install_v653.py" --project . --dry-run
python "$patch\install_v653.py" --project .
```

安装器校验补丁文件 SHA-256 和四份被替换源码的 V6.5.2 原始 SHA-256，若已有本地修改则在写入任何文件前停止；新增文件如果已存在（例如旧预览模块）也会先备份。原文件保存在项目根目录 `backup_v653_...` 中。遇到基线不匹配不要强制覆盖，可根据差异合并。若要手动回退，先停服务，再按备份 `installation.json` 恢复原存在的文件，移除本次新增且原本不存在的文件；不要删除数据目录。

## 运行

```powershell
cd D:\projects\ChatBI
python -B -X utf8 evaluation/test_v653_finish.py
python -B -X utf8 evaluation/test_enterprise_ui.py
python -m streamlit run app_agent_lab.py --server.port 8507
```

打开 http://localhost:8507 。原 .env、模型、MySQL 只读账号、历史 SQLite 会话仍按原入口读取。左侧高级配置默认折叠；固定 Top-5、统一知识、编译器优先、结构化结论、分析契约、Fact-ID 和补充检查默认启用。API 与数据库设置在「连接与高级配置」内。

可另开终端运行不访问 API/DB 的离线预览：

```powershell
python -m streamlit run app_enterprise_preview.py --server.port 8508
```

## 变更

- `app_agent_lab.py`：实际入口集成；商务蓝灰样式、历史搜索、新会话、四个可直接点击的业务示例、折叠高级设置、保留会话导出和历史复用。配置字段仍为密码类型，错误不回显敏感异常内容。
- `src/chatbi_enterprise_ui.py`：主回答保留业务结论、表格、图表、风险提示与简短状态；比较和配送分解在确定性摘要精确匹配时以 KPI 卡替换摘要行。技术信息集中于一个默认折叠的审计面板（数据证据、可信验证、SQL 与工具、检索与性能、原始报告）；可下载原始报告及完整 JSON。保留原始证据/输出、历史复用、季度排名、显式图表和降级数据。配送分箱图按自然顺序展示；不同量纲不混画；不向模型或数据库请求额外图表数据。
- `src/chatbi_answer_contract.py`：只在两份可信证据分别精确覆盖两个已声明期间且指标/州/维度/粒度一致、展示匹配时接受联合覆盖；拒绝缺期间、歧义、未核验、截断和合并期间替代。没有直接合计或平均比率。
- `src/chatbi_plan_review.py` 与 `src/chatbi_main_agent.py`：加强分析规划提示；产品入口启用有条件的补充检查。当模型已声明的全部任务为 values、没有派生事实、存在本轮证据且声明容量尚有余量时，在现有预算内最多多调用一次模型，使用严格 JSON 提议遗漏分析任务，不改原始声明、不另查库、不扩大原指标/区域/维度/时间范围。补充项由现有确定性分析器验证计算；失败、缺证据或 unresolved 明确保留 partial。不是独立意图认证，不覆盖所有规划错误；无声明或已有派生事实的其他遗漏不会触发这次检查。旧 runner 不显式开启此选项时默认关闭额外检查，但提示及报告变更仍属于新版本。主Agent revision 为 main-agent-fact-report-2，旧版本会话兼容。
- `src/chatbi_fact_report.py`：单月显示 YYYY-MM，跨月保留起止；报告标题同口径范围合并并中文化；报告协议提示强化；仅在已验证完整 share 或 contribution 表确实包含相同证据的全部原始数值时去除重复的 values 展示。不修改 Fact ID、SQL、原始证据、数值精度或安全恢复机制。
- N02：保留候选报告严格校验和程序恢复；没有 N02 实际候选原文及 finish_reason，不能确定其异常根因，未放宽协议。

## 测试与边界

在提供的核心源码与哈希匹配的知识库上进行了离线测试：新增 14 项 unittest（含正反例及 N01/N03 的固定数据、模拟模型与模拟执行）；6 项 UI unittest（包含 1368 轮 E2/E4 历史结果 mock 回放）；原有 Fact-ID 89 项核心检查通过（原测试另 3 项 benchmark 配置检查因缺 `evaluation/run_benchmark.py` 未执行）；九个既有相关测试脚本退出 0。原 SQL compiler 测试显式跳过真实 SQLGlot 部分。另五个脚本因缺 benchmark 包/挑战题文件/runner/CSV 等未完整执行，见 `TEST_RESULTS_V653.txt`。未安装真实 Streamlit、SQLGlot、OpenAI 等运行依赖，无法启动浏览器或调用真实 DeepSeek/MySQL；没有产生新的真实 API 实验结果。Mock 通过不代表真实模型必然正确声明，也不代表浏览器视觉兼容性已验证。

## 本机验收

先测试界面，再使用四个独立新会话重新输入 N01–N04 原题（见 `evaluation/v653_acceptance_gold.json`，**不要把标准答案发给 Agent**）。N01 必须显示占比、分母；N02 若恢复成功不应判作正常候选核验通过；N03 检查27州、总净变化346及实际声明任务是否完整；N04 检查两期数值、分解项和图表顺序。将本次会话 JSON 导出用于诊断（先检查有无敏感信息），如果失败保留原始报告与工具追溯。建议另选2–4道不同区域、期间和表达方式的问题作验收，不能据此估计总体准确率。不需要重跑1080和144次正式实验。
