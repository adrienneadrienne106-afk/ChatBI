import { useState } from "react";
import {
  Activity,
  Banknote,
  CalendarDays,
  Coins,
  MapPin,
  RefreshCw,
  ShoppingBag,
  Users,
} from "lucide-react";
import { fmt, metricLabels, useData, type Row, type Status } from "./api";
import { Chart, Heading, Notice, Source, Table } from "./ui";

type Board = {
  start: string;
  end: string;
  kpi: Row;
  monthly: Row[];
  dimensions: { state: Row[]; category: Row[] };
};
const metrics = [
  ["sales_amount", "BRL", Banknote],
  ["total_orders", "笔", ShoppingBag],
  ["average_order_value", "BRL", Coins],
  ["purchasing_users", "人", Users],
] as const;

export function Dashboard({
  theme,
  status,
}: {
  theme: string;
  status?: Status;
}) {
  const [start, from] = useState("2018-01"),
    [end, to] = useState("2018-08");
  const [metric, select] = useState("sales_amount"),
    [dim, dimension] = useState<"state" | "category">("state");
  const board = useData<Board>("dashboard?start=" + start + "&end=" + end);
  const series = (key: string) => ({
    title: metricLabels[key],
    labels: board.data!.monthly.map((r) => String(r.month)),
    values: board.data!.monthly.map((r) =>
      r[key] == null ? null : Number(r[key]),
    ),
  });
  const range = (
    v: string,
    fn: (v: string) => void,
    label: string,
    isStart: boolean,
  ) => (
    <select value={v} aria-label={label} onChange={(e) => fn(e.target.value)}>
      {(status?.months || [v]).map((m) => (
        <option key={m} disabled={isStart ? m > end : m < start}>
          {m}
        </option>
      ))}
    </select>
  );
  const rows = board.data?.dimensions[dim].slice(0, 8) || [];
  return (
    <>
      <Heading
        title="经营看板"
        detail="按下单月份查看 Olist 电商的交易规模、客户与销售分布。"
      >
        <button className="btn" onClick={board.reload}>
          <RefreshCw size={16} />
          刷新数据
        </button>
      </Heading>
      <div className="filterbar">
        <div className="inline">
          <CalendarDays size={17} />
          <strong>统计期间</strong>
          {range(start, from, "起始月份", true)}
          <span>至</span>
          {range(end, to, "结束月份", false)}
        </div>
        <Source>Olist 历史快照 · MySQL 只读查询</Source>
      </div>
      {!board.data ? (
        <Notice error={board.error} retry={board.reload} />
      ) : (
        <>
          <div className="kpis">
            {metrics.map(([key, unit, Icon]) => (
              <article className="panel kpi" key={key}>
                <div className="k-label">
                  <span>{metricLabels[key]}</span>
                  <Icon size={18} />
                </div>
                <div className="k-num">
                  {fmt(board.data!.kpi[key], unit === "BRL" ? 2 : 0)}
                  <small>{unit}</small>
                </div>
                <div className="k-foot">
                  <span>期内月度走势</span>
                  <Chart data={series(key)} theme={theme} mini />
                </div>
              </article>
            ))}
          </div>
          <div className="board-grid">
            <section className="panel">
              <div className="panel-head">
                <div>
                  <h2>
                    <Activity />
                    经营趋势
                  </h2>
                  <p>
                    {start} — {end} · 月度汇总
                  </p>
                </div>
                <select
                  aria-label="趋势指标"
                  value={metric}
                  onChange={(e) => select(e.target.value)}
                >
                  {metrics.map(([k]) => (
                    <option key={k} value={k}>
                      {metricLabels[k]}
                    </option>
                  ))}
                </select>
              </div>
              <div className="legend">
                <i />
                {metricLabels[metric]}（
                {metrics.find(([k]) => k === metric)?.[1]}）
              </div>
              <Chart theme={theme} data={series(metric)} />
            </section>
            <section className="panel">
              <div className="panel-head">
                <div>
                  <h2>
                    <MapPin />
                    销售额排名
                  </h2>
                  <p>所选期间 · 前 {rows.length} 名 · BRL</p>
                </div>
                <select
                  value={dim}
                  aria-label="排名维度"
                  onChange={(e) => dimension(e.target.value as typeof dim)}
                >
                  <option value="state">客户州</option>
                  <option value="category">品类</option>
                </select>
              </div>
              <ol className="ranks">
                {rows.map((r, i) => (
                  <li key={String(r.dimension_value)}>
                    <span className="rank-no">
                      {String(i + 1).padStart(2, "0")}
                    </span>
                    <div>
                      <div className="between">
                        <span>{r.dimension_value}</span>
                        <b>{fmt(r.sales_amount, 2)}</b>
                      </div>
                      <div className="track">
                        <i
                          style={{
                            width:
                              (Number(rows[0].sales_amount) > 0
                                ? (100 * Number(r.sales_amount)) /
                                  Number(rows[0].sales_amount)
                                : 0) + "%",
                          }}
                        />
                      </div>
                    </div>
                  </li>
                ))}
              </ol>
            </section>
          </div>
          <section className="panel">
            <div className="panel-head">
              <div>
                <h2>月度经营明细</h2>
                <p>
                  销售额取已送达商品明细金额。购买用户数在各统计期间内去重。
                </p>
              </div>
            </div>
            <Table
              columns={["month", ...metrics.map((m) => m[0]), "mom_pct"]}
              rows={board.data.monthly.map((r) => [
                r.month,
                ...metrics.map(([k, u]) => fmt(r[k], u === "BRL" ? 2 : 0)),
                fmt(r.mom_pct, 2),
              ])}
            />
          </section>
        </>
      )}
    </>
  );
}
