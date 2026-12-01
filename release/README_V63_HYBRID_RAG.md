# ChatBI V6.3 — 混合RAG候选版

## 安装
关闭 Streamlit，将累计补丁覆盖到 `D:\projects\ChatBI` 根目录。保留现有数据、.env、SQLite 会话及数据库。版本 `main-agent-hybrid-rag-1`，历史 request-risk-2 证据兼容。

```powershell
cd D:\projects\ChatBI
python -B -X utf8 evaluation/test_hybrid_retrieval.py
python -B -X utf8 evaluation/run_retrieval_eval.py
```

以上不需要联网、MySQL、DeepSeek。没有本地 Embedding 索引时只测 BM25，dense/RRF 指标明确标记 not_measured。

## 真正向量检索

使用本地 Sentence Transformers + BAAI/bge-small-zh-v1.5；不使用 DeepSeek 聊天模型冒充向量模型，也不使用随机/哈希向量冒充语义检索。首次需下载模型（外部 Hugging Face 连接、磁盘空间及 CPU 环境）；下载过程不提交用户问题或数据库记录。以下是在你本机执行的配置步骤，当前开发容器未真实验证预训练模型加载。

```powershell
python -m pip install "sentence-transformers>=3.4,<6"
python -B -X utf8 evaluation/build_embedding_index.py --allow-download
python -B -X utf8 evaluation/run_retrieval_eval.py --require-dense
```

已有模型目录时，可使用 `python evaluation/build_embedding_index.py --model "D:\models\bge-small-zh-v1.5"`（不加 --allow-download）。默认输出 `models/chatbi_embedding/encoder` 与 `index.json`；仅此构建脚本显式允许下载，运行时 local_files_only=True。修改指标文本、别名后重建索引。此目录不是补丁内容。重建时请关闭 Streamlit。不要更换 encoder 文件而不重建 index。

## 实现

- `src/chatbi_hybrid.py`：中文字符 unigram/bigram 与英文 token；BM25 (k1=1.5,b=0.75)；向量 L2 归一化、余弦排名；RRF，k=60，两个 top10 排名合并；top5 种子；显式指标保留；已有业务相关依赖 DEPS 的循环安全 BFS；最多12个指标，超预算/宽泛请求/无明确锚点时回退完整25项词典。
- `src/chatbi_retrieval.py`：新增 hybrid，原 retrieval/full 保留；仅选择指标知识与最多3个 SQL 参考示例，技术 schema、关系、质量规则全部保留。依赖关系仅为业务相关知识，并非公式等价，例如总订单数不能直接用作客单价分母。
- `src/chatbi_main_agent.py` / `app_agent_lab.py`：主Agent复杂SQL后端支持三种知识模式；原确定性编译器和配送算子无需向量检索。UI 可切回原有检索。新候选默认 hybrid，索引不可用则降级 BM25，trace 记录 effective_mode/dense_status/fallback_reason/seed_metrics/dependency_metrics/rankings。
- `evaluation/retrieval_challenge_v63.json`：60条人工指标相关性样本（25显式、25改写、10多指标；40 dev/20 holdout）。不注入提示词，不是外部独立盲测。gold 是请求的指标，不是所有可能有用的依赖。
- `evaluation/run_retrieval_eval.py`：排名 Recall@5、Hit@1、MRR、固定5槽 Precision@5；实际注入覆盖、知识 UTF-8 字节数、回退次数、延迟；种子 vs 依赖扩展消融（不计全量回退）；按题类与划分报告。没有真实 dense 不计 RRF 分数。`--require-dense` 遇到降级直接停止。

## 可选真实 NL2SQL 对照（消耗 API）

```powershell
python -B -X utf8 evaluation/run_eval_v3.py --split holdout --limit 12 --variants v3_retrieval v3_hybrid
```

这是原有 V3 同一后端、同一 gold SQL、关闭自动纠错的比较，验证检索对 SQL 结果、模型 Token 与耗时的影响；并非主Agent端到端评测。需要真实 Embedding 索引、只读 MySQL 及 DeepSeek 密钥。脚本会提示输入密码和密钥（不显示）。建议先完成免费检索评测再决定是否运行。后续如需全部对照，可加入 v3_full。

## 当前结果与边界

真实离线：60题 BM25 Recall@5 97.5%，旧别名排名55%；改写题96% vs 0%。实际词典注入覆盖两者都是100%，因为保守回退；BM25降级新策略平均注入15.35项，原策略12.50项，新策略目前知识体积更大，并不能声称省Token。真实预训练 Embedding / RRF / SQL端到端均待本机验证；28项控制测试和7个回归脚本通过，真实SQLGlot因环境缺依赖跳过，模型与数据库模拟的测试不是实际在线结果。无明确指标锚点仍全量回退；没有校准置信阈值，不强行缩小词典。25项指标的小知识库无需部署向量数据库。
