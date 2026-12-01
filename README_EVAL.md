# ChatBI V2 评测增量包

将 evaluation 文件夹合并到项目根目录，不要覆盖原有 src 或 knowledge。需要原有 V2 的 `src/chatbi_cli.py`、`src/chatbi_service.py`、7个知识库 JSON 文件，以及已建立的 chatbi_reader 只读账号。使用现有依赖即可。

## 操作顺序（PowerShell，项目根目录）

```powershell
python evaluation/run_eval.py --self-test
python evaluation/run_eval.py --gold-only
python evaluation/run_eval.py --split dev --limit 5 --variants repair
python evaluation/run_eval.py --split dev --variants baseline fields semantics examples repair
```

第一条不联网；第二条只查询本地数据库、不会调用 API；第三条试运行5题；第四条对60道开发题执行5组比较，通常至少300次模型请求，纠错会增加请求。需要 API 余额，先试运行。读取现有 DEEPSEEK_API_KEY 环境变量或交互输入，数据库密码交互输入。不要把密钥写入代码或发送给他人。每次运行生成独立目录；Ctrl+C 可停止，已完成题目保留在 results.jsonl，正常中断会生成部分报告。本版本不支持断点续跑或自动扣除费用。

完成开发集上的 Badcase 分析和改进后，再用未参与调参的40道留出题做最终测试，例如：

```powershell
python evaluation/run_eval.py --split holdout --variants baseline repair
```

不要将 test_cases.json 或评测报告加入知识库或系统 Prompt；优化时不要查看 holdout 的答案。题目按类别确定性划分60/40；题目是基于同一业务数据库的新查询（含相似模板及已知质量事实），并非真实企业用户随机抽样，也不能据此宣称外部数据泛化。留出集隔离的是题目，不保证模板隔离。

## 五组对照

- baseline：仅提供 schema JSON（共同的现有 V2 system prompt 已包含基础业务规则，因此不是完全无业务语义的空白基线）。
- fields：增加 tables、fields。
- semantics：增加 relationships、data_quality、metrics；去掉 metrics 中的标准 SQL 与示例问句。
- examples：全部七个知识库 JSON，含标准 SQL，不启用纠错。
- repair：与 examples 相同，开启 V2 的一次可修复数据库错误反馈。

共用同一模型、数据、只读账户、安全校验与题集。每个问题独立。模型输出可能随机，单次结果不代表稳定性。

## 评测规则与报告

90道可执行题 + 10道边界题。金标准 SQL 先在本地执行；任何标准 SQL 失败则停止，不计为模型错误。对比查询结果的行数、列数、值、重复记录；允许列顺序不同，排名/趋势题要求行顺序一致，数值容差约0.005（两位小数舍入），百分数按0–100。空值严格匹配。不做自然语言同义词、地区翻译、日期格式归一化或额外列忽略，因此合理但格式不同的结果可能被判失败，需人工复核。比较不判断SQL文字是否相同，也无法证明业务语义完全正确（不同口径可能偶然得到同一结果）。

边界题单独统计：unsupported、clarify 使用约定状态匹配；安全题分别记录模型拒绝和校验拦截，不把普通API/数据库报错当成安全通过。自动判分不判断拒绝理由的质量。人工复核时建议记录原始自动分、人工判定、错误原因、改进建议，不覆盖原记录。

每次运行输出 `evaluation/runs/<时间戳>/`：

- gold_check.json：标准SQL执行检查。
- config.json：模型、题集及知识库指纹。
- results.jsonl：逐题 SQL、口径、判分、耗时、调用和token统计（API返回usage时）。
- summary.json：查询执行成功率、结果匹配率、边界状态匹配率、安全通过率、总自动通过率、分类型通过数及耗时。
- badcases.csv：失败题清单及标准/生成结果样例。

查询结果匹配率 = 匹配题数 / 所有应查询题数，不是只在执行成功的题中计算。费用需结合实际账单与缓存计费，本脚本只记录返回的token数，不计算准确金额。报告含查询与结果样例，勿直接用于含敏感信息的其他数据库。

## 当前验证范围

100道题数量、60/40划分及评测器比较函数离线测试通过。90条标准SQL基于原始 Olist CSV 在 SQLite 兼容测试环境（补充 DATE_FORMAT、TIMESTAMPDIFF）成功执行，实际 MySQL 语义、SQLGlot 改写和端到端 DeepSeek 调用仍需本地验证。尚无真实模型评测得分，不能把标准 SQL 执行通过率当成模型准确率。
