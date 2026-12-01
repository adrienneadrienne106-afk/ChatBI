"""Project data sources and public result projection for the Web workspace."""
import csv
import json
import os
from pathlib import Path

from src.chatbi_enterprise_ui import COMPLETE, LABELS, STATUS, VERIFY, ordered_chart
from src.chatbi_main_agent import REVISION

ROOT = Path(__file__).resolve().parents[1]
E2 = "evaluation/runs/benchmark_20261128_225011_925637"
E4 = "ChatBI_E4_final_audit/summary.csv"
RETRIEVAL = "evaluation/runs/retrieval_20261128_194049_010679/summary.json"


def read_json(path):
    return json.loads((ROOT / path).read_text(encoding="utf-8-sig"))


def evaluations():
    report = read_json(E2 + "/summary.json")
    manifest = read_json(E2 + "/manifest.json")
    rows = [dict(r, configuration=manifest["methods"][r["method"]])
            for r in report["summary"] if r["endpoint"] == "numeric_success" and r["kind"] == "all"]
    with (ROOT / E4).open(encoding="utf-8-sig", newline="") as file:
        ablation = list(csv.DictReader(file))
    retrieval = read_json(RETRIEVAL)
    return {"current_revision": REVISION, "e2": rows, "e2_source": E2 + "/summary.json",
            "e2_revision": manifest["revision"], "e2_meta": report["meta"],
            "e4": ablation, "e4_source": E4, "retrieval": retrieval["all"],
            "retrieval_source": RETRIEVAL}


def public_result(result):
    fields = ("revision", "answer", "status", "seconds", "sql_executions", "model_calls",
              "ranks", "views", "query_trace", "trace", "context_retrieval", "fact_bank",
              "events", "request_decision", "premise_checks", "conclusion_verification", "evidence")
    data = {key: result.get(key) for key in fields}
    cv = result.get("conclusion_verification") or {}
    status = result.get("status")
    completeness = (cv.get("completeness") or {}).get("status")
    data["labels"] = [label for label in (STATUS.get(status, status), VERIFY.get(cv.get("status"), cv.get("status")),
                                         COMPLETE.get(completeness, completeness)) if label]
    warnings = [result["web_quota_notice"]] if result.get("web_quota_notice") else []
    if status == "partial" or completeness == "incomplete_declared_contract":
        warnings.append("部分分析或核验尚未完成，请结合证据阅读。")
    if cv.get("status") in {"recovered_fact_report", "evidence_only_fallback", "incomplete", "evidence_only"} or cv.get("candidate_status") in {"incomplete", "evidence_only_fallback"}:
        warnings.append("候选报告未完整通过核验，本轮使用恢复结果或证据展示。")
    charts = []
    for view in result.get("views") or []:
        if view.get("sql_verification") in {"business_semantics_unconfirmed", "business_semantics_failed_shadow", "safety_and_aggregate_gate_only"}:
            warnings.append("部分数据的业务语义尚未完全验证。")
        chart = ordered_chart(view)
        if chart:
            records, _, field, order = chart
            values = {r["label"]: r["value"] for r in records}
            charts.append({"title": LABELS.get(field, field), "labels": order, "values": [values[k] for k in order]})
    data.update(warnings=list(dict.fromkeys(warnings)), charts=charts)
    return data


def sanitize(value):
    """Stored historical tool errors may contain configuration or credentials."""
    secrets = [v for k in ("DEEPSEEK_API_KEY", "CHATBI_DB_PASSWORD", "CHATBI_DEMO_ACCESS_CODE") if (v := os.getenv(k))]
    def redact(obj):
        if isinstance(obj, dict):
            return {k: redact(v) for k, v in obj.items() if not any(s in k.lower() for s in
                    ("password", "api_key", "authorization", "secret", "connection_string"))}
        if isinstance(obj, list):
            return [redact(v) for v in obj]
        if isinstance(obj, str):
            for secret in secrets:
                obj = obj.replace(secret, "[已隐藏]")
        return obj
    return redact(value)
