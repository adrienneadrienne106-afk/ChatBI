import { useState } from "react";
import { BookOpen, Search } from "lucide-react";
import { fmt, useData, type Row } from "./api";
import { Chart, Heading, Notice, Source, Table } from "./ui";

type Metric = {
  metric_id: string;
  label_zh: string;
  domain: string;
  definition: string;
  formula: string;
  source_tables: string[];
  grain: string;
  filters: string;
  time_field: string;
  time_scope: string;
  unit: string;
  sql: string;
  example_question: string;
  note: string;
};
export function Knowledge({ ask }: { ask: (q: string) => void }) {
  const { data, error, reload } = useData<{ metrics: Metric[]; note: string }>(
    "metrics",
  );
  const [search, find] = useState(""),
    [domain, scope] = useState("全部"),
    [id, pick] = useState("");
  const rows = (data?.metrics || []).filter(
    (m) =>
      (domain === "全部" || m.domain === domain) &&
      [m.label_zh, m.metric_id, m.definition, ...m.source_tables]
        .join(" ")
        .toLowerCase()
        .includes(search.toLowerCase()),
  );
  const m = rows.find((v) => v.metric_id === id) || rows[0];
  return (
    <>
      <Heading
        title="指标知识库"
        detail={
          data
            ? data.metrics.length +
              " 项业务指标，统一维护统计口径、计算逻辑与来源。"
            : "读取业务指标定义。"
        }
      />
      {!data ? (
        <Notice error={error} retry={reload} />
      ) : (
        <>
          <div className="filterbar">
            <label className="search">
              <Search />
              <input
                aria-label="查找指标"
                placeholder="搜索指标、英文名称或表名"
                value={search}
                onChange={(e) => find(e.target.value)}
              />
            </label>
            <select
              value={domain}
              aria-label="业务域"
              onChange={(e) => scope(e.target.value)}
            >
              {["全部", ...new Set(data.metrics.map((m) => m.domain))].map(
                (x) => (
                  <option key={x}>{x}</option>
                ),
              )}
            </select>
          </div>
          <div className="archive-grid">
            <section className="panel library">
              <div className="panel-head">
                <h2>指标目录</h2>
                <span className="count">{rows.length}</span>
              </div>
              <div className="library-list">
                {rows.map((x) => (
                  <button
                    key={x.metric_id}
                    onClick={() => pick(x.metric_id)}
                    className={m?.metric_id === x.metric_id ? "chosen" : ""}
                  >
                    <b>{x.label_zh}</b>
                    <small>{x.metric_id}</small>
                  </button>
                ))}
              </div>
            </section>
            <section className="panel article">
              {m ? (
                <>
                  <div className="article-kicker">
                    <BookOpen size={16} />
                    {m.domain} · 指标定义
                  </div>
                  <h2>{m.label_zh}</h2>
                  <p className="meta">{m.metric_id}</p>
                  <p>{m.definition}</p>
                  <div className="spec-grid">
                    {[
                      ["统计粒度", m.grain],
                      ["计量单位", m.unit],
                      ["统计条件", m.filters],
                      ["时间字段", m.time_field],
                      ["时间口径", m.time_scope],
                      ["关联数据表", m.source_tables.join(" · ")],
                    ].map(([l, v]) => (
                      <div key={l}>
                        <small>{l}</small>
                        <b>{v || "—"}</b>
                      </div>
                    ))}
                  </div>
                  <h3>计算逻辑</h3>
                  <pre>{m.formula}</pre>
                  <details>
                    <summary>参考 SQL</summary>
                    <pre>{m.sql}</pre>
                  </details>
                  {m.note && <p>{m.note}</p>}
                  {m.example_question && (
                    <button
                      className="btn primary"
                      onClick={() => ask(m.example_question)}
                    >
                      用此指标提问
                    </button>
                  )}
                </>
              ) : (
                <Notice text="没有匹配的指标。" />
              )}
            </section>
          </div>
        </>
      )}
    </>
  );
}
type EvalRow = {
  method: string;
  eligible: number;
  correct: number;
  accuracy: number | null;
  mean_all_token: number | null;
  mean_all_seconds: number | null;
  missing_token_n: number;
  configuration: { sql_primary: string; context_mode: string };
};
type Evaluation = {
  current_revision: string;
  e2: EvalRow[];
  e2_source: string;
  e2_revision: string;
  e2_meta: { n_recorded: number; reviewed_task_runs: number };
  e4: Row[];
  e4_source: string;
  retrieval: {
    n: number;
    ranking: Record<string, { recall_at_5?: number; status: string }>;
  };
  retrieval_source: string;
};
const pct = (x: number | null | undefined) =>
  x == null ? "—" : fmt(x * 100, 2) + "%";
export function EvaluationPage({ theme }: { theme: string }) {
  const { data: d, error, reload } = useData<Evaluation>("evaluations"),
    [tab, set] = useState(0);
  const tabs = ["架构基线对比", "结论消融实验", "指标检索召回"];
  return (
    <>
      <Heading
        title="效果评测"
        detail="读取已归档实验报告，按原始分母比较方法与运行成本。"
      />
      {!d ? (
        <Notice error={error} retry={reload} />
      ) : (
        <>
          <div className="version-note">
            <b>当前工作台 · V6.5.4</b>
            <span>
              {d.current_revision} · 尚无本次 Web 改造后的全量基准成绩。
            </span>
          </div>
          <div className="tabs">
            {tabs.map((t, i) => (
              <button key={t} aria-pressed={i === tab} onClick={() => set(i)}>
                {t}
              </button>
            ))}
          </div>
          <section className="panel eval">
            <div className="panel-head">
              <div>
                <h2>
                  {
                    [
                      "E2 · 架构基线对比",
                      "E4 · 主回答补充复核",
                      "RAG · 指标检索排名",
                    ][tab]
                  }
                </h2>
                <p>
                  {tab === 0
                    ? "V6.5.2 · " +
                      d.e2_meta.n_recorded +
                      " 次运行 · 已人工审核任务 " +
                      d.e2_meta.reviewed_task_runs +
                      " 次"
                    : tab === 1
                      ? "V6.5.2 · 四组结论方案 · 非盲辅助复核"
                      : "V6.3 历史检索实验 · " +
                        d.retrieval.n +
                        " 条人工相关性标注"}
                </p>
              </div>
            </div>
            {tab === 0 ? (
              <>
                <Chart
                  theme={theme}
                  type="bar"
                  data={{
                    title: "自动数值证据匹配率 (%)",
                    labels: d.e2.map((r) => r.method),
                    values: d.e2.map((r) =>
                      r.accuracy == null
                        ? null
                        : Number((r.accuracy * 100).toFixed(2)),
                    ),
                  }}
                />
                <Table
                  columns={[
                    "组别",
                    "SQL / 上下文",
                    "匹配 / 有效",
                    "自动数值匹配率",
                    "平均 Token",
                    "耗时 (秒)",
                    "Token 缺测数",
                  ]}
                  rows={d.e2.map((r) => [
                    r.method,
                    r.configuration.sql_primary +
                      " / " +
                      r.configuration.context_mode,
                    r.correct + " / " + r.eligible,
                    pct(r.accuracy),
                    fmt(r.mean_all_token, 1),
                    fmt(r.mean_all_seconds, 2),
                    r.missing_token_n,
                  ])}
                />
                <p>
                  自动准确率仅衡量数值证据匹配。均值沿用原报告，Token
                  缺测时显示「—」。任务成功率另需人工审核。
                </p>
              </>
            ) : tab === 1 ? (
              <>
                <Table
                  columns={[
                    "组别",
                    "运行数",
                    "参考数值匹配",
                    "派生事实匹配",
                    "主回答核心通过",
                    "平均 Token",
                    "耗时 (秒)",
                  ]}
                  rows={d.e4.map((r) => [
                    r.method,
                    r.n,
                    r.reference_match,
                    r.derived_match,
                    r.main_core_success + " / " + r.n,
                    fmt(r.mean_tokens, 1),
                    fmt(r.mean_seconds, 2),
                  ])}
                />
                <p>
                  核心通过要求底层、派生事实、完整性均通过且未见明显数值错误。此批辅助复核有独立于
                  E2 的口径。
                </p>
              </>
            ) : (
              <>
                <Table
                  columns={["检索方法", "Recall@5", "测量状态"]}
                  rows={Object.entries(d.retrieval.ranking).map(([k, v]) => [
                    k,
                    pct(v.recall_at_5),
                    v.status === "measured" ? "已测量" : "未测量",
                  ])}
                />
                <p>
                  Recall@5
                  衡量前五项候选覆盖相关指标的比例。该报告单独衡量检索阶段。
                </p>
              </>
            )}
            <Source>
              {[d.e2_source, d.e4_source, d.retrieval_source][tab]}
            </Source>
          </section>
        </>
      )}
    </>
  );
}
