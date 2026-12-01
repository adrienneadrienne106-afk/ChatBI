# V6.2 请求风险修复2：配送时长与差评关联工具
依赖已安装 V6.2 request-risk-1。覆盖补丁同名文件，不覆盖数据、凭证或会话。版本 main-agent-request-risk-2。

用户问题“配送时间导致差评率上升吗？”是探索性关联分析时，主Agent可自主调用 analyze_delivery_reviews；严格因果效应仍不可由描述统计识别。工具可省略 period，默认主要历史覆盖期2017-01至2018-08（并非完整原始快照）；可省略 customer_state，默认全站；grain 支持 period/month。已有明确限制应传入，不得暗中更改。工具失败应说明错误，不能从单次失败推断数据不可用。

工具生成固定结构、参数化日期和州的SQL。有效已送达订单分箱 [0,3]、(3,7]、(7,14]、(14,+∞) 天；先排除NULL和负时长，LEFT JOIN有效评价，订单数COUNT DISTINCT，评价数COUNT有效记录，差评数SUM指示变量。程序用Decimal算百分比，无评价时为缺失。评价可能一单多条，因此评价数可能大于订单数。这是配送有效子总体条件差评率，不是全状态标准差评率。不能把关联解释为因果，也不保证LLM叙述正确。无通用复杂分析框架；新增有限分析算子，不替代query_flexible。

## 本地验证
```
python -B -X utf8 evaluation/test_delivery_analysis.py --live
python -m streamlit run app_agent_lab.py --server.port 8507
```
第一条不调用API，验证真实SQLGlot安全门、MySQL查询和独立CSV参考结果。无--live时仅SQLite兼容执行，绕过AST门用于数值验证。
实际开发环境SQLite/pandas四组查询28个分组匹配；模型调用协议为模拟；SQLGlot缺失，未实测真实MySQL/DeepSeek。四个旧回归脚本正常退出。新的评测比较双方均提供新增分析工具；不得与旧版本数据混为同一实验。

启动后先新建会话，输入“配送时间导致差评率上升吗？”，检查工具追溯是否为 analyze_delivery_reviews、SQL是否执行成功、结果是否有四组。若失败导出会话JSON，便于具体排查；不要上传API密钥或数据库密码。
