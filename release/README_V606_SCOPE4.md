# V6.0.6 scope-4 累积回归补丁

## 安装
关闭 Streamlit，备份 ChatBI 源码，将本 ZIP 解压到 D:\projects\ChatBI（src、evaluation、release 应直接位于项目根目录）。覆盖同名文件。包含 scope-2、lookup-route 以及 scope-4 的代码，不需要逐个安装旧补丁。不会覆盖数据、会话数据库、知识库或密钥。重新启动 Streamlit，确认侧栏显示 `V6.0.6 · scope-4`，使用自动选择、均衡模式。

## 修复
- `src/chatbi_context_v6.py`：统一识别纯时间追问（和/与/跟、年份、月份、季度），显式年份覆盖此前时间。识别完全超出知识库订单快照的期间；不会把没有观测的数据当作零销售额。仅部分重叠的期间不在此处拒答。
- `src/chatbi_agent_v6.py`：`lookup_followup_intent` 依据连续历史中的用户原话识别简单单指标取数；失败或澄清的纯时间追问不清空指标。对维度、筛选及复杂分析保守处理，不按单指标整体汇总强行覆盖。保留原有强制分析选项。
- `src/chatbi_service_v3.py`：对已确认的简单时间追问补充期间整体聚合指令；校验返回行数、标准指标列和期间标签。错误粒度或模型重复澄清时最多修正一次，不把月度数据冒充季度结果。确定性计算两期变化（后期相对前期，零分母不计算相对变化）。不代表完整 SQL 业务语义检查。
- `src/chatbi_ui_v6.py`：超出快照的期间直接返回 unsupported；显示比较变化、版本标识，保存 route/period_intent 等追溯信息。
- 保留 scope-2 的 SQL 时间范围与只读校验，未放宽 Agent 聚合安全门。

## 测试结果
新增 `evaluation/test_v606_period_followup.py` 20 项断言/场景通过；`test_v606_lookup_route.py`、`test_v606_scope.py`、`test_v606.py`、`test_v6.py`、`test_v602.py`、`test_v603.py`、`test_v604.py` 正常结束。模型、部分校验及数据库接口为模拟，环境没有 SQLGlot/Streamlit/DeepSeek/MySQL。涉及真实 SQLGlot 的分支跳过；`test_v605.py` 未运行。真实 API、MySQL、UI 尚待用户验证。

## 验收
新建会话依次输入：2018年第二季度商品销售额是多少？／跟第一季度相比呢／2019年呢／2017／2017年呢。季度参考历史值 Q1 2,704,438.38、Q2 2,807,156.64 BRL，后期增加 102,718.26（约3.80%）。2019 应返回快照范围提示，2017 应保留销售额指标，查询全年合计，不能杜撰金额。若出错导出本轮 JSON，检查 context_revision、route、confirmed_time_scope、period_intent、attempts。原有 scope-2 修复仍需通过完整本地依赖环境验收。

## 限制
此轮只针对可明确解析的简单期间追问。不是任意自然语言的完整语义框架；不实现 V6.1 动态编译器，不实现全维度与筛选条件确定性继承，不将返回形状检查当作 SQL 公式正确性验证。已知快照依据 knowledge/data_quality.json，不自动读取实时覆盖日期。用户本地此前为何进入 Agent 路径，缺少该次 JSON 和实际版本，尚不能确定。
