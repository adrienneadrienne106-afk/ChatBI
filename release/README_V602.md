# ChatBI V6.0.2 maintenance patch

Requires installed V6.0 (and earlier V1–V5 dependencies). Extract into the existing ChatBI root, overwrite only files included in this patch. Back up those files first. SQLite session schema is unchanged; past conversations are not recomputed or overwritten. V5.1.3 stays unchanged.

## Changes
- Fixed tools accept YYYY-MM and exact inclusive calendar month boundary dates (start = first day; end = last day). Reject partial months, invalid dates and out-of-scope periods; existing user context and equal-length checks remain. Prompt prefers deterministic sales decomposition and grouping periods for generic queries.
- Dedicated no-tools JSON-mode report generation after evidence collection, using compact evidence instead of full tool transcript. Extra call may increase latency/token count; not benchmarked. If generation fails, only verified or deterministically rendered evidence is returned, with partial status.
- Cross-evidence comparisons for a conservative subset of single-value SELECTs: same metric, unit, label, query shape and filters except explicit non-overlapping order-purchase date bounds; ignores redundant purchase-time NOT NULL in that narrow shape. Unconfirmed SQL shapes are not compared. This is NOT general SQL equivalence or business semantic validation. Same-table chronological two-period fallback and fixed-tool evidence rendering also supported. Reported percentages computed from available returned precision.
- Limited named-metric comparison coverage check, and missing sales decomposition check for growth/decline follow-ups. Not a general task-completeness verifier. Model claim counts and program-added fact counts separate; invalid model claims remain errors. Duplicate suggestion types are deduplicated; logistics/review checks added as suggestions, not causal conclusions.
- More precise failed-query stage/error diagnostics, without relaxing SQL security. One historical category query's exact failure is still unknown. No changes to underlying fixed calculation definitions or original query permissions.

## Test
```
python evaluation/test_v6.py
python evaluation/test_v602.py
python -m streamlit run app_v6.py --server.port 8506
```
Stop old Streamlit before restart. In new conversations repeat:
1. 2018年第二季度商品销售额是多少？ → 和第一季度相比呢？ → 为什么增长了？有没有潜在问题？
2. 分析2018年5月和6月的平均履约时长及差评率的变化，并提出核查建议。

Expect case 1 fixed tool calls to work when valid exact month boundaries are supplied; sales decomposition/partial status must be honestly shown. Case 2 should compare 11.42 → 9.24 days, 11.93% → 10.77%, if unchanged SQL/metric scope. Export new conversations for live acceptance. No requirement of full verification if actual new tool errors or unsupported claims occur.

Offline tests replay actual aggregate snapshots and exact tool arguments against SQLite fixture / mocked model. Actual MySQL, DeepSeek and Streamlit not run here. SQLGlot-specific tests skipped here (dependency absent); run them locally. V6.1 semantic SQL compiler/verifier remains future work. No claim that query values independently checked against the original database.
