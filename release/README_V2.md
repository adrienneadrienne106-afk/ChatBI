# ChatBI V2 网页版增量包

将 app.py 放到现有 ChatBI 根目录，将 src/chatbi_service.py 放进现有 src 目录。保留 src/chatbi_cli.py 和 knowledge 下的7个JSON，不需要重新建库。不要替换整个 src 文件夹。

安装依赖：`python -m pip install streamlit plotly pandas python-dotenv openai pymysql cryptography sqlglot`

启动：`python -m streamlit run app.py`

在侧栏填入 DeepSeek API Key（已有环境变量可留空）及 chatbi_reader 密码，测试连接。不要使用root。可选：在项目根目录创建 .env（参考 .env.v2.example），不要上传该文件；将 .env、evaluation/query_log_v2.jsonl 加入现有 .gitignore。若日志中有敏感业务问题，不要公开。

V2：复用V1校验与只读执行；对指定的SQL执行错误最多纠错一次；不同维度的UNION结果分组展示；表格、指标卡、单指标图表及CSV下载；记录阶段耗时及尝试状态。本版本不支持多轮上下文、独立任务规划、自动归因或LLM结果解读。图表最多展示前20个类别，查询仍受V1的100行展示上限限制。历史快照不是实时数据。

注意：问题和业务知识会发给DeepSeek；自动纠错时也会发送前次SQL及限定范围内的数据库错误信息。结果数据和密码不发送。SQL解析只是辅助防护，实际授权边界为MySQL只读账户。对于公开部署还需要进一步权限隔离、资源限制和安全测试。
