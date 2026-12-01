# V6.1.4 风险感知执行候选版

依赖 V6.1.3（及此前编译器、period 契约补丁）。新版本 `main-agent-risk-1`，兼容旧主Agent历史记录。旧工作台不变。

## 执行策略
- 编译器支持的标准工具参数：低风险、原有编译及安全门，不额外调用LLM。
- 生成SQL通过原安全、总体及时间检查，再经AST；pass有限契约通过，直接执行；fail不查库，最多修复一次。
- unknown：高风险。有完整单指标、无额外过滤、下单时间、受支持粒度的显式QuerySpec时，候选查询通过安全及结果校验后，使用原V612编译器生成不同参考SQL，比较完整分组键及聚合值；计数精确匹配，其他指标绝对误差<=0.005（原评测业务容差）。同库两条路径一致不是独立数据源证明；分两次连接，不保证事务快照一致，假设历史库静态。
- 不一致：不向Agent返回候选结果，记录 reference_validation 错误及差异。参考不可用、复杂查询无同口径参考：保持 business_semantics_unconfirmed；可显示探索数据，程序将本轮标成 partial 并附提示，不提供可信排名或程序比较。自然语言尚未独立验证，模型仍可能错误推断。
- 主Agent单轮逻辑查询4次、工具10次、主模型轮次7次；共享执行预算模型请求15次、SQL预留8次（参考也计入）、参考2次。预算在调用前扣减；拒绝、编译门失败等可能导致预留与实际执行事件不同。没有强制总墙钟上限，单次网络超时沿用原配置。未增加面向所有复杂查询的AST规则。

## 能力边界
当前生产标准7指标优先编译，所以参考复核主要用于有同口径QuerySpec的生成SQL路径（可通过固定SQL回放或关闭直接编译但启用adaptive来对照）。主Agent自由文本复杂查询没有可靠的结构化参考契约，当前不会强行复核，也不会标为已验证。下一步需为典型复杂分析构造明确工具契约/独立计算路径。风险标签是规则分类，不是概率估计。尚未完成自然语言结论校验或高风险意图识别挑战。

## 运行
```powershell
python -B -X utf8 evaluation/test_risk_execution.py
python -B -X utf8 evaluation/run_risk_eval.py --live
python -m streamlit run app_agent_lab.py --server.port 8507
```
`run_risk_eval` 重放原4个Unknown及4个错误变体（非独立盲测），比较仅AST与自适应；需本机SQLGlot/MySQL/CHATBI_DB_PASSWORD，无真实API调用。固定SQL发生拒绝时重放同SQL，因此不是修复能力实验；旧安全门可能先拦截。输出 `evaluation/runs/risk_*/summary.json` 和 `cases.json`。预算中的model计数在重放中仅表示生成槽位，非真实API请求。不能预设检出率。

## 本地离线验证
新增32项规则/模拟集成检查通过；旧主Agent、编译器、语义和period回归脚本均正常结束。当前容器无SQLGlot、PyMySQL、OpenAI，未实际运行MySQL回放或真实模型。V613真实AST结果来自用户本地之前日志，本轮不冒充重新运行。详见 v614_test_log.txt。
