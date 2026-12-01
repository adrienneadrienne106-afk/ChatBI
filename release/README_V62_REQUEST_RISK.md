# ChatBI V6.2 请求风险协议（main-agent-request-risk-1）

安装基线：V6.1.4 风险执行补丁及此前依赖补丁。停止 Streamlit 后将 ZIP 内文件解压到项目根目录。原数据、凭证、历史会话均不覆盖。旧 main-agent-risk-1 等证据可继续复用；旧证据不会自动升级为可信。

## 原理
- 主 Agent 保留自然语言上下文与原生工具调用，不新增必经的意图分类器。普通问候、指标解释、明确查询仍走原路径。
- `resolve_request` 是模型主动选择的终止工具：澄清（时间、指标、维度、指代、比较对象、粒度）或不可回答（数据缺失、超出快照、任务不支持、因果识别不足、证据不足）。参数合法性由程序检查，消息是模型生成而非独立核验结果。该工具必须单独调用，与查询并行的整批调用不执行；它不会主动撤销此前已执行的查询。
- `check_premise` 是确定性核验工具：模型抽取用户声称的增减方向、指标与期间，选择已有可信证据；程序验证指标、期间、整体聚合粒度、无额外筛选、可信状态、数值、前后顺序及期间标签。计数精确比较，其他指标使用 0.01 绝对单位的保守方向不确定带（两次 0.005 参考容差），不把微小变化或严格不变当成已确认事实。边界月份保守返回 uncertain。仅支持标准无筛选的两段非重叠、按时间先后排列的整体期间。
- 结果 supported / contradicted / uncertain，不证明因果。矛盾时程序直接生成纠正答复并终止当前轮次，展示证据编号；不让模型继续按错误前提归因。多任务问题中其他任务可能需要另问。支持或不确定时仍由主 Agent 继续解释。
- 请求风险协议可由 `MainAgent(..., request_risk=False)` 关闭；对照保持 V6.1.4 编译、AST、复核、预算及历史等底层链路不变。新版默认启用。

## 本地验证
```
cd D:\projects\ChatBI
python -B -X utf8 evaluation/test_request_risk.py
python -B -X utf8 evaluation/run_request_risk_eval.py --smoke
python -B -X utf8 evaluation/run_request_risk_eval.py --live --variant both --smoke
```
第二条仅预览，无 API；第三条共 28 轮真实交互（14轮/架构），连接本地 MySQL 和 DeepSeek，消耗 API。需本地环境变量/`.env` 配置，不要上传凭证。先检查 smoke，完整评测可运行：
```
python -B -X utf8 evaluation/run_request_risk_eval.py --live --variant both --limit-singles 40 --limit-groups 10
```
40 单轮+10组多轮（29轮），每架构69轮，共138轮。单轮按 dev 30 / holdout 10 预划分；非外部盲测。`--split holdout --limit-singles 10 --limit-groups 0` 可仅运行单轮保留组。结果路径 `evaluation/runs/request_risk_*/`：`summary.json`、`turns.jsonl`、`review.csv`。人工审核 CSV 中的正确性和说明列，尤其是澄清是否必要、模型是否误解用户、证据是否满足实际业务问题、是否有过度因果推断。自动检查记录结构、证据和调用数，不代替人工评估。基线可以直接用自然语言澄清，无结构化工具不自动判错。

工作台：`python -m streamlit run app_agent_lab.py --server.port 8507`。

## 本轮测试与限制
新增 27 项模拟测试通过；6 个脚本正常退出，SQLGlot真实解析检查在当前容器中缺依赖跳过。未实际调用 DeepSeek/MySQL，未实测风险识别率、澄清率、端到端正确率。前提方向和证据契约由程序核验，但用户语义到工具参数的对应仍由模型负责，模型可能跳过工具或选择错误指标。复杂筛选、任意多指标前提和因果效应不在本版确定性核验范围；自然语言报告尚未独立事实校验。终止工具消息仍可能错误。保留这些边界，避免将试验成功等同于通用准确率。
