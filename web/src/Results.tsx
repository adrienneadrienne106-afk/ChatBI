import { useState } from "react";
import Markdown from "react-markdown";
import remarkGfm from "remark-gfm";
import {
  Braces,
  CheckCheck,
  Database,
  Download,
  FileText,
  ListFilter,
  Network,
  Workflow,
} from "lucide-react";
import {
  date,
  download,
  fmt,
  metricLabels,
  statusLabel,
  useData,
  type Report,
  type Result,
  type Series,
} from "./api";
import { Chart, Code, Heading, Notice, Table } from "./ui";

function factsChart(r: Result): Series[] {
  const ids = r.conclusion_verification?.rendered_fact_ids || [];
  return (r.fact_bank?.derived_facts || []).flatMap((f) => {
    if (!ids.includes(f.fact_id) || !f.rows?.length) return [];
    const rows = f.rows,
      key = (
        { share: "share_pct", contribution: "delta", rank: "value" } as Record<
          string,
          string
        >
      )[f.kind];
    let points: [unknown, unknown][] = [];
    if (key) points = rows.map((row) => [row.group, row[key]]);
    else if (f.kind === "compare")
      points = [
        [rows[0].base_period, rows[0].base],
        [rows[0].current_period, rows[0].current],
      ];
    else if (f.kind === "delivery_decomposition")
      points = [
        ["组内效应", rows.at(-1)?.within_pp],
        ["结构效应", rows.at(-1)?.structure_pp],
      ];
    if (
      points.length < 2 ||
      points.length > 100 ||
      points.some(
        ([k, v]) => k == null || v == null || !Number.isFinite(Number(v)),
      )
    )
      return [];
    const name = metricLabels[f.metric || ""] || f.metric || "分析事实";
    const kind = (
      {
        share: "占比 (%)",
        contribution: "净变化",
        rank: "排名",
        compare: "跨期比较",
        delivery_decomposition: "变化分解（百分点）",
      } as Record<string, string>
    )[f.kind];
    return [
      {
        title:
          name +
          " · " +
          kind +
          (f.unit && ["contribution", "rank", "compare"].includes(f.kind)
            ? " (" + f.unit + ")"
            : ""),
        labels: points.map((p) => String(p[0])),
        values: points.map((p) => Number(p[1])),
      },
    ];
  });
}

export function Answer({ r, theme }: { r: Result; theme: string }) {
  const charts = r.charts.length ? r.charts : factsChart(r);
  return (
    <div className="answer">
      <div className="badges">
        {r.labels.map((v, i) => (
          <span
            className={
              "badge " + (i === 0 && r.status === "success" ? "good" : "")
            }
            key={i}
          >
            {v}
          </span>
        ))}
      </div>
      {r.warnings.map((w) => (
        <p className="warning" key={w}>
          {w}
        </p>
      ))}
      <div className="prose">
        <Markdown remarkPlugins={[remarkGfm]} skipHtml>
          {r.answer || "此记录未保存回答正文。"}
        </Markdown>
      </div>
      {charts.map((c, i) => (
        <section className="report-chart" key={i}>
          <h3>{c.title}</h3>
          <Chart
            data={c}
            theme={theme}
            type={
              c.labels.every((x) => /^\d{4}-\d{2}$/.test(x)) ? "line" : "bar"
            }
          />
        </section>
      ))}
      {!!r.ranks?.length && (
        <details>
          <summary>季度排名与数据覆盖</summary>
          <Code data={r.ranks} />
        </details>
      )}
      {!!r.views?.length && (
        <details>
          <summary>结果明细 · {r.views.length} 个视图</summary>
          {r.views.map((v, i) => (
            <section className="inset" key={i}>
              <h3>{metricLabels[v.metric || ""] || v.metric || v.id}</h3>
              <p>{v.interpretation}</p>
              {v.truncated && <p className="warning">此视图已截断</p>}
              <Table columns={v.columns || []} rows={v.rows || []} />
            </section>
          ))}
        </details>
      )}
      <div className="result-foot">
        执行 {fmt(r.seconds, 2)} 秒 <span>·</span> SQL {fmt(r.sql_executions)}{" "}
        次 <span>·</span> 模型 {fmt(r.model_calls)} 次
      </div>
    </div>
  );
}

function Trace({ r }: { r: Result }) {
  const groups = [
    {
      name: "RAG 指标检索",
      icon: ListFilter,
      description: r.context_retrieval
        ? "检索模式 " +
          String(r.context_retrieval.mode || "未记录") +
          " · 初选 " +
          fmt(r.context_retrieval.candidate_count) +
          " 项"
        : "无检索记录",
      data: r.context_retrieval,
    },
    {
      name: "Agent 工具调用",
      icon: Workflow,
      description: (r.trace?.length || 0) + " 条工具记录",
      data: r.trace,
    },
    {
      name: "SQL 生成与执行",
      icon: Braces,
      description: fmt(r.sql_executions) + " 次 SQL 执行",
      data: r.query_trace,
    },
    {
      name: "语义校验与数据证据",
      icon: Database,
      description: (r.evidence?.length || 0) + " 份查询证据",
      data: r.evidence,
    },
    {
      name: "Fact Bank 与结论核验",
      icon: CheckCheck,
      description: r.labels.slice(1).join(" · ") || "核验状态未记录",
      data: {
        conclusion: r.conclusion_verification,
        facts: r.fact_bank,
        premises: r.premise_checks,
        decision: r.request_decision,
      },
    },
    {
      name: "执行事件与耗时",
      icon: Network,
      description: (r.events?.length || 0) + " 条执行事件",
      data: r.events,
    },
  ];
  return (
    <div className="timeline">
      {groups.map(({ name, icon: Icon, description, data }) => (
        <details key={name}>
          <summary>
            <span className="timeline-icon">
              <Icon size={18} />
            </span>
            <span>
              <b>{name}</b>
              <small>{description}</small>
            </span>
          </summary>
          {data && (Array.isArray(data) ? data.length > 0 : true) ? (
            <div className="audit-body">
              {name === "SQL 生成与执行" &&
                r.query_trace?.map(
                  (q, i) =>
                    typeof q.sql === "string" && <pre key={i}>{q.sql}</pre>,
                )}
              {name === "Agent 工具调用" && (
                <div className="badges">
                  {r.trace?.map((t, i) => (
                    <span className="badge" key={i}>
                      {String(t.tool)} · {String(t.status)}
                    </span>
                  ))}
                </div>
              )}
              <Code data={data} />
            </div>
          ) : (
            <p className="inset muted">此轮没有记录这一环节。</p>
          )}
        </details>
      ))}
    </div>
  );
}
export function Archive({
  trace,
  theme,
  initial,
  revision,
}: {
  trace: boolean;
  theme: string;
  initial: string;
  revision: number;
}) {
  const list = useData<Report[]>("reports", revision);
  const [choice, pick] = useState(initial),
    [search, filter] = useState("");
  const rows =
    list.data?.filter((x) =>
      x.question.toLowerCase().includes(search.toLowerCase()),
    ) || [];
  const selected = rows.find((r) => r.id === choice) || rows[0];
  const detail = useData<{ question: string; result: Result }>(
    selected ? "reports/" + selected.id : null,
  );
  return (
    <>
      <Heading
        title={trace ? "执行追溯" : "分析报告"}
        detail={
          trace
            ? "查看每轮分析留存的检索、工具调用、SQL 与事实核验记录。"
            : "浏览已保存的问数结果，核对结论、数据证据与图表。"
        }
      />
      {!list.data ? (
        <Notice error={list.error} retry={list.reload} />
      ) : (
        <div className="archive-grid">
          <section className="panel library">
            <div className="panel-head">
              <h2>历史分析</h2>
              <span className="count">{list.data.length}</span>
            </div>
            <input
              placeholder="搜索问题"
              aria-label="搜索归档问题"
              value={search}
              onChange={(e) => filter(e.target.value)}
            />
            <div className="library-list">
              {rows.map((x) => (
                <button
                  key={x.id}
                  className={selected?.id === x.id ? "chosen" : ""}
                  onClick={() => pick(x.id)}
                >
                  <b>{x.question}</b>
                  <small>
                    {date(x.created)} · {statusLabel[x.status] || x.status}
                  </small>
                </button>
              ))}
            </div>
          </section>
          <section className="panel article">
            {!selected ? (
              <Notice text="没有匹配的分析记录。" />
            ) : !detail.data ? (
              <Notice error={detail.error} retry={detail.reload} />
            ) : (
              <>
                <div className="article-kicker">
                  <FileText size={16} />
                  {trace ? "执行记录" : "会话报告"}
                  <button
                    className="iconbtn"
                    aria-label="下载当前记录"
                    onClick={() =>
                      download(
                        trace ? "追溯.json" : "分析报告.md",
                        trace
                          ? JSON.stringify(detail.data, null, 2)
                          : "# " +
                              selected.question +
                              "\n\n" +
                              (detail.data?.result.answer || ""),
                      )
                    }
                  >
                    <Download size={16} />
                  </button>
                </div>
                <h2>{detail.data.question}</h2>
                <p className="meta">
                  {date(selected.created)} · {selected.revision}
                </p>
                {trace ? (
                  <Trace r={detail.data.result} />
                ) : (
                  <>
                    <Answer r={detail.data.result} theme={theme} />
                    {!!detail.data.result.evidence?.length && (
                      <details>
                        <summary>
                          事实依据 · {detail.data.result.evidence.length} 份证据
                        </summary>
                        {detail.data.result.evidence.map((e, i) => (
                          <div key={i} className="inset">
                            <b>{e.id}</b>
                            <p>{e.interpretation}</p>
                            <small>{e.sql_verification}</small>
                            <Table
                              columns={e.columns || []}
                              rows={e.rows || []}
                            />
                          </div>
                        ))}
                      </details>
                    )}
                  </>
                )}
              </>
            )}
          </section>
        </div>
      )}
    </>
  );
}
