import { useEffect, useState } from "react";

export type Dict = Record<string, unknown>;
export type Cell = string | number | boolean | null;
export type Row = Record<string, Cell>;
export type Series = {
  title: string;
  labels: string[];
  values: (number | null)[];
};
export type Evidence = {
  id?: string;
  metric?: string;
  columns?: string[];
  rows?: Cell[][];
  interpretation?: string;
  sql?: string;
  sql_verification?: string;
  truncated?: boolean;
};
export type Fact = {
  fact_id: string;
  metric?: string;
  kind: string;
  unit?: string;
  rows?: Row[];
  source_evidence_ids?: string[];
};
export type Result = {
  status: string;
  labels: string[];
  warnings: string[];
  answer: string;
  revision: string;
  seconds: number | null;
  sql_executions: number | null;
  model_calls: number | null;
  charts: Series[];
  evidence: Evidence[] | null;
  views: Evidence[] | null;
  ranks: Dict[] | null;
  fact_bank: { derived_facts?: Fact[] } | null;
  conclusion_verification: {
    status?: string;
    rendered_fact_ids?: string[];
  } | null;
  query_trace: Dict[] | null;
  trace: Dict[] | null;
  events: Dict[] | null;
  context_retrieval: Dict | null;
  request_decision: Dict | null;
  premise_checks: unknown;
};
export type Session = { id: string; title: string; updated: string };
export type Turn = {
  id: string;
  question: string;
  created: string;
  result: Result | null;
};
export type Report = {
  id: string;
  session_id: string;
  question: string;
  created: string;
  status: string;
  revision: string;
};
export type Status = {
  revision: string;
  version: string;
  months: string[];
  model_configured: boolean;
  db_configured: boolean;
};

export async function request(path: string, init?: RequestInit) {
  const res = await fetch("/api/" + path, init);
  if (res.status === 401) window.location.assign("/access");
  if (!res.ok) {
    const body = await res.json().catch(() => ({}));
    throw new Error(
      typeof body.detail === "string"
        ? body.detail
        : "请求失败，请检查服务连接或输入参数。",
    );
  }
  return res;
}

export function useData<T>(path: string | null, revision = 0) {
  const key = path + ":" + revision;
  const [state, set] = useState<{ key: string; data?: T; error?: string }>({
    key: "",
  });
  const [retry, refresh] = useState(0);
  useEffect(() => {
    if (!path) return;
    const abort = new AbortController();
    set({ key });
    request(path, { signal: abort.signal })
      .then((r) => r.json())
      .then((data) => {
        if (!abort.signal.aborted) set({ key, data });
      })
      .catch((e) => {
        if (!abort.signal.aborted) set({ key, error: e.message });
      });
    return () => abort.abort();
  }, [path, key, retry]);
  return {
    ...(state.key === key ? state : {}),
    reload: () => refresh((n) => n + 1),
  };
}

export const fmt = (value: unknown, digits = 0) =>
  value == null || value === "" || !Number.isFinite(Number(value))
    ? "—"
    : Number(value).toLocaleString("zh-CN", {
        maximumFractionDigits: digits,
        minimumFractionDigits: digits,
      });
export const date = (time: string) =>
  new Date(time).toLocaleString("zh-CN", {
    year: "numeric",
    month: "2-digit",
    day: "2-digit",
    hour: "2-digit",
    minute: "2-digit",
    hour12: false,
  });
export const statusLabel: Record<string, string> = {
  success: "已返回",
  partial: "部分完成",
  unavailable: "数据不支持",
  clarify: "待澄清",
  error: "执行失败",
  failed: "执行失败",
};
export const metricLabels: Record<string, string> = {
  sales_amount: "商品销售额",
  total_orders: "总订单量",
  average_order_value: "客单价",
  purchasing_users: "购买用户数",
  sales_orders: "有商品明细的已送达订单数",
  delivered_orders: "已送达订单量",
  items_sold: "商品销量",
  month: "月份",
  mom_pct: "销售额环比 (%)",
  period: "期间",
  group_name: "分组",
  state: "客户州",
  category: "品类",
  negative_review_rate: "差评率",
  value: "数值",
};
export function download(
  name: string,
  text: string,
  type = "text/plain;charset=utf-8",
) {
  const url = URL.createObjectURL(new Blob([text], { type }));
  const link = document.createElement("a");
  link.href = url;
  link.download = name;
  link.click();
  setTimeout(() => URL.revokeObjectURL(url), 1000);
}
