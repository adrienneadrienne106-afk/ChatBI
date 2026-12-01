# V6.3.1 · 自适应指标上下文 / Agentic RAG

## 安装
关闭工作台。累计补丁覆盖到 `D:\projects\ChatBI`（保持 src、evaluation、release 等目录结构）。从最初 ChatBI.zip 也可按累计补丁安装。保留本机 `.env`、MySQL、data、models、历史会话。原 V6.3 索引文档与指纹没有改变，无需重新下载模型或重建索引。工作台版本 `main-agent-context-rag-1`，原 V6.3 历史证据兼容。

```powershell
cd D:\projects\ChatBI
python -B -X utf8 evaluation/test_agent_context.py
python -B -X utf8 evaluation/run_context_replay.py
python -m streamlit run app_agent_lab.py --server.port 8507
```

工作台默认选“自适应候选＋自主检索”，可切换“完整目录（对照）”“固定Top-5（对照）”。MainAgent 类构造器默认 full 以保留既有评测的全目录行为；工作台显式传入 adaptive。复杂SQL知识检索仍可独立切换。旧版本会话可继续使用。

## 架构与取舍
- full：完整25项简要目录，不执行前置检索；top5：沿用V6.3混合排序选前5，固定候选；adaptive：显式指标保留、一般问题3/5项、多指标或诊断8项，识别出宽泛请求/候选空/过多继承时全量。只对精确短问候跳过候选。动态预算为启发式，不是校准过的置信度。
- 前置RAG是建议，不是意图分类或权限。没有把候选变成指标enum；完整目录中合法ID仍可由模型直接使用。历史上下文、已有工具、SQL安全门和风险执行预算不减少；保留近期业务证据涉及的指标，避免只根据短追问匹配。
- adaptive新增 search_metrics(query, top_k)，无SQL、无额外独立模型服务，最多2次成功补充检索，依然消耗主Agent工具及可能的下一轮模型预算。top_k=25直接全目录，不能依据候选缺失宣称指标不存在。补充结果随工具消息返回，不修改初始系统消息。索引缺失会记录BM25降级。
- 7项编译指标仍直接走编译器；标准查询已有合法ID但不支持编译时，使用 exact 按ID查知识定义 + 递归依赖 + 对应SQL示例，保留完整schema、关联、安全与数据质量规则。开放复杂SQL保留原V6.3检索。`exact_focus=False`可恢复后端旧检索路径。所有对照组默认用相同exact后端，避免把后端节省归因给前置目录。
- 目录中新增 compiled 布尔标记，避免在工具描述中重复列出全部7个编译指标。部分指标ID仍出现在其他固定工具说明/历史证据中；目录数量不等于模型可见指标数。历史与工具描述未压缩；不承诺一定节省Token。
- `context_retrieval` 记录初始候选、显式与继承指标、排名、降级、搜索结果、越过初始目录使用指标等。模型usage原始Token保留；缓存字段有报告才记录，不推算实际费用。

## 本地真实对照实验
需现有只读MySQL、DeepSeek Key、SQLGlot、已构建的本地Embedding索引；使用本机.env，不上传密钥。以下命令会消耗真实API额度并执行只读查询。先跑6题×3组（18轮）：

```powershell
python -B -X utf8 evaluation/run_agent_context_eval.py --live --variant all --limit 6 --require-dense
```

完整12题×3组，另加三轮真实上下文追问（45轮）：

```powershell
python -B -X utf8 evaluation/run_agent_context_eval.py --live --variant all --limit 12 --include-dialogue --require-dense
```

结果：`evaluation/runs/agent_context_日期时间/summary.json` 和 `turns.jsonl`。同一模型、问题、后端、预算；按组轮换执行顺序以缓解缓存顺序影响，并非完全控制缓存或模型随机性。full是当前架构的全目录对照，不是旧版逐字复现。自动核验指标工具选择（并非唯一正确路由）、指定期间整体数值证据、复用图表标记；参考来自已有CSV计算和原V5.1金标，不是外部盲测。未编译指标未确认业务语义时仍可能partial。数值匹配不等于自然语言正确，需人工核验SQL筛选、最终文字和业务口径。缺失usage统计为null，失败也纳入分母。`--require-dense`仅预热确认，仍须核查逐题dense_status，运行时降级如实记录。报告区分主Agent与后端及缓存字段。

## 已完成验证
- 27项新增机制测试通过；8个原回归脚本退出0。SQLGlot、PyMySQL、OpenAI、Streamlit及Sentence Transformers在本开发容器不可用；未执行真实AST、DeepSeek、MySQL或Streamlit UI。配送CSV SQLite/pandas回归仍通过。
- 用用户V6.3的实际60题ranking记录回放新候选策略：完整目录25项/100%；Top5 5项/97.5%；adaptive 4.5667项/97.5%。完整覆盖分别60/58/58。漏检P18、M09尚待真实自主检索恢复，未修改排名算法或使用gold挑选候选。完整目录平均2460 UTF-8字节，adaptive 448.72字节；仅指初始指标目录，不是总Prompt或真实Token。回放不是重新运行真实Embedding，不测检索耗时，题集有设计偏差。可使用 `run_context_replay.py --replay "本机V6.3评测cases.json"` 复现。
