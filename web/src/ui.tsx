import { useEffect, useRef, type ReactNode } from "react";
import { Database, AlertCircle, LoaderCircle, Layers3 } from "lucide-react";
import * as echarts from "echarts/core";
import { BarChart, LineChart } from "echarts/charts";
import {
  GridComponent,
  TooltipComponent,
  AriaComponent,
} from "echarts/components";
import { CanvasRenderer } from "echarts/renderers";
import { metricLabels, type Series } from "./api";

echarts.use([
  BarChart,
  LineChart,
  GridComponent,
  TooltipComponent,
  AriaComponent,
  CanvasRenderer,
]);
export function Heading({
  title,
  detail,
  children,
}: {
  title: string;
  detail: string;
  children?: ReactNode;
}) {
  return (
    <header className="heading">
      <div>
        <h1>{title}</h1>
        <p>{detail}</p>
      </div>
      {children}
    </header>
  );
}
export function Notice({
  error,
  retry,
  text,
}: {
  error?: string;
  retry?: () => void;
  text?: string;
}) {
  return (
    <div
      className={"notice " + (error ? "error" : "")}
      role={error ? "alert" : "status"}
    >
      {error ? (
        <AlertCircle />
      ) : text ? (
        <Layers3 />
      ) : (
        <LoaderCircle className="spin" />
      )}
      <span>{error || text || "正在读取数据…"}</span>
      {error && retry && <button onClick={retry}>重试</button>}
    </div>
  );
}
export function Source({ children }: { children: ReactNode }) {
  return (
    <small className="source">
      <Database size={14} />
      {children}
    </small>
  );
}
export function Table({
  columns,
  rows,
}: {
  columns: string[];
  rows: unknown[][];
}) {
  return (
    <div className="table-scroll" tabIndex={0}>
      <table>
        <thead>
          <tr>
            {columns.map((c, i) => (
              <th key={i}>{metricLabels[c] || c}</th>
            ))}
          </tr>
        </thead>
        <tbody>
          {rows.map((r, i) => (
            <tr key={i}>
              {r.map((c, j) => (
                <td key={j}>
                  {c == null
                    ? "—"
                    : typeof c === "object"
                      ? JSON.stringify(c)
                      : String(c)}
                </td>
              ))}
            </tr>
          ))}
        </tbody>
      </table>
      {!rows.length && <p className="muted p-4">没有记录</p>}
    </div>
  );
}
export function Chart({
  data,
  theme,
  type = "line",
  mini = false,
}: {
  data: Series;
  theme: string;
  type?: "bar" | "line";
  mini?: boolean;
}) {
  const ref = useRef<HTMLDivElement>(null);
  useEffect(() => {
    if (!ref.current) return;
    const el = ref.current,
      chart = echarts.init(el);
    const color = getComputedStyle(el).getPropertyValue("--accent").trim();
    const muted = getComputedStyle(el).getPropertyValue("--muted").trim();
    const grid = getComputedStyle(el).getPropertyValue("--line").trim();
    chart.setOption({
      aria: { enabled: !mini },
      animation: false,
      color: [color],
      textStyle: { fontFamily: "Inter, Microsoft YaHei, sans-serif" },
      grid: mini
        ? { top: 4, bottom: 2, left: 2, right: 2 }
        : { top: 22, bottom: 18, left: 4, right: 20, containLabel: true },
      tooltip: mini
        ? { show: false }
        : { trigger: "axis", renderMode: "richText", confine: true },
      xAxis: {
        type: "category",
        show: !mini,
        boundaryGap: type === "bar",
        data: data.labels,
        axisTick: { show: false },
        axisLine: { lineStyle: { color: grid } },
        axisLabel: { color: muted, margin: 14, hideOverlap: true },
      },
      yAxis: {
        type: "value",
        show: !mini,
        scale: mini,
        splitNumber: 4,
        splitLine: { lineStyle: { color: grid, type: "dashed" } },
        axisLabel: {
          color: muted,
          formatter: (v: number) =>
            Math.abs(v) >= 1e6
              ? v / 1e6 + "M"
              : Math.abs(v) >= 1e3
                ? v / 1e3 + "k"
                : String(v),
        },
      },
      series: [
        {
          name: data.title,
          type,
          data: data.values,
          symbol: "circle",
          showSymbol: !mini,
          symbolSize: 6,
          barMaxWidth: 42,
          itemStyle: { borderRadius: type === "bar" ? [3, 3, 0, 0] : 0 },
          lineStyle: { width: mini ? 1.6 : 2.8 },
          areaStyle:
            type === "line" ? { opacity: mini ? 0.08 : 0.09 } : undefined,
        },
      ],
    });
    const ob = new ResizeObserver(() => chart.resize());
    ob.observe(el);
    return () => {
      ob.disconnect();
      chart.dispose();
    };
  }, [data, theme, type, mini]);
  return (
    <div
      ref={ref}
      className={mini ? "spark" : "chart"}
      role={mini ? "presentation" : "img"}
      aria-label={mini ? undefined : data.title}
    />
  );
}
export function Code({ data }: { data: unknown }) {
  return <pre>{JSON.stringify(data, null, 2)}</pre>;
}
