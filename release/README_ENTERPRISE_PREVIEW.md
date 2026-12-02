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
