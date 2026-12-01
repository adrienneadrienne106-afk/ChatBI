# V6.1.1 · query-spec-2

累积覆盖补丁。相对上版新增：识别相对于上一单季度的当年排名；QuerySpec 记录目标季度、比较范围与季度粒度；普通问数服务在原有校验后计算名次；UI 展示升序/降序名次和边界季度说明。原有安全校验不放宽。

根因：continuation 未识别相对排名表达，导致 spec 丢失历史指标和时间，仍走普通 NL2SQL。此补丁仅解决可明确识别的单指标、无额外筛选、单季度相对排名。多指标或复杂筛选、无明确季度时澄清。不能视为通用记忆系统。常规非数据对话与历史证据复用尚未实现。

2018 年 Q4 是数据覆盖边界季度，排除出可比季度排名。覆盖日期并不证明完整观测或指标语义正确。模拟测试使用虚构季度数值，不代表 Olist 真实排名。未连接真实 API/MySQL/Streamlit，SQLGlot 依赖缺失；模拟测试替换了 SQL 验证和 DB 调用。

本地覆盖后运行：

```powershell
python -B -X utf8 evaluation/test_v611_rank.py
python -B -X utf8 evaluation/test_v611.py
python -m streamlit run app_v6.py --server.port 8506
```

左栏应显示 V6.1.1 · query-spec-2。新会话依次输入“2018年第二季度配送时长”“在当年排第几”。导出会话 JSON 检查 query_spec.rank_target、period_rank、context_turns、route、context_revision。
