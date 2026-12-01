"""Run from the project root: python -m uvicorn web_api.app:app --port 8765"""
import asyncio
import os
import threading
from concurrent.futures import ThreadPoolExecutor
from contextlib import asynccontextmanager
from functools import lru_cache
from pathlib import Path
from typing import Annotated
from httpx import Client as HTTPClient

from dotenv import load_dotenv
from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import JSONResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles
from openai import OpenAI
from pydantic import BaseModel, StringConstraints

from src import chatbi_analytics as analytics
from src.chatbi_cli import load_knowledge
from src.chatbi_main_agent import MainAgent, REVISION
from src.chatbi_sessions_v6 import Store, dump
from . import data
from .access import WorkspaceAccess

load_dotenv(data.ROOT / ".env", override=False)
pool = ThreadPoolExecutor(max_workers=3)
gate = threading.Lock()
active = set()


@asynccontextmanager
async def lifespan(app):
    yield
    pool.shutdown(wait=True)


app = FastAPI(title="ChatBI Workspace", lifespan=lifespan)
access = WorkspaceAccess(data.ROOT)


@app.middleware("http")
async def protect_workspace(request: Request, call_next):
    return await access.dispatch(request, call_next)


@app.exception_handler(Exception)
async def unexpected(request, exc):
    return JSONResponse({"detail": "服务端读取或保存失败，请检查数据文件及服务日志。"}, status_code=500)


@lru_cache
def store():
    default_name = "chatbi_web_demo.sqlite3" if access.code else "chatbi_main_agent_lab.sqlite3"
    return Store(Path(os.getenv("CHATBI_WEB_SESSION_DB") or data.ROOT / "data" / default_name))


class Question(BaseModel):
    question: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=4000)]


@app.get("/api/status")
def status():
    return {"revision": REVISION, "version": "V6.5.4", "months": analytics.MONTHS,
            "model_configured": bool(os.getenv("DEEPSEEK_API_KEY")),
            "db_configured": bool(os.getenv("CHATBI_DB_PASSWORD"))}


@app.get("/api/metrics")
def metrics():
    return data.read_json("knowledge/metrics.json")


@app.get("/api/evaluations")
def evaluations():
    return data.evaluations()


@app.get("/api/dashboard")
def dashboard(start: str = "2018-01", end: str = "2018-08"):
    try:
        analytics.bounds(start, end)
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from None
    try:
        with analytics.mysql_reader(os.getenv("CHATBI_DB_PASSWORD", "")) as read:
            return analytics.dashboard(read, start, end)
    except Exception:
        raise HTTPException(503, "无法读取 Olist 数据库，请检查服务端只读账户及 MySQL 连接。") from None


@app.get("/api/sessions")
def sessions(search: str = ""):
    return data.sanitize(store().list(search))


@app.post("/api/sessions", status_code=201)
def new_session():
    return {"id": store().new()}


def require_session(sid):
    with store().db() as db:
        if not db.execute("SELECT 1 FROM conversations WHERE id=?", (sid,)).fetchone():
            raise HTTPException(404, "分析会话不存在")


@app.get("/api/sessions/{sid}/turns")
def turns(sid: str):
    require_session(sid)
    return data.sanitize([{**t, "result": data.public_result(t["result"]) if t["result"] else None}
                          for t in store().turns(sid)])


@app.get("/api/reports")
def reports():
    with store().db() as db:
        rows = db.execute("""SELECT id, session_id, question, created,
            json_extract(result,'$.status') AS status, json_extract(result,'$.revision') AS revision
            FROM turns WHERE result IS NOT NULL ORDER BY rowid DESC""").fetchall()
    return data.sanitize([dict(row) for row in rows])


@app.get("/api/reports/{tid}")
def report(tid: str):
    import json
    with store().db() as db:
        row = db.execute("SELECT question,result FROM turns WHERE id=? AND result IS NOT NULL", (tid,)).fetchone()
    if row is None:
        raise HTTPException(404, "找不到已归档的分析")
    return data.sanitize({"question": row["question"], "result": data.public_result(json.loads(row["result"]))})


def run_agent(question, history):
    denied = []
    def meter(request):
        if access.code:
            try:
                access.quotas.apply("model", 86400, access.model_limit)
            except HTTPException as exc:
                denied.append(exc.detail)
                raise

    # The transport hook covers planning, SQL repair and report verification.
    with HTTPClient(event_hooks={"request": [meter]}, follow_redirects=False) as transport:
        with OpenAI(api_key=os.environ["DEEPSEEK_API_KEY"], base_url="https://api.deepseek.com",
                    timeout=60, max_retries=0, http_client=transport) as client:
            agent = MainAgent(client, os.getenv("DEEPSEEK_MODEL", "deepseek-flash"), load_knowledge(),
                              os.getenv("CHATBI_DB_PASSWORD", ""), retrieval_mode="unified", context_mode="top5",
                              enable_conclusion=True, enable_answer_contract=True, enable_fact_report=True, enable_plan_review=True)
            try:
                result = agent.run(question, history)
            except Exception:
                if not denied:
                    raise
                result = {"question": question, "revision": REVISION, "status": "error", "answer": denied[0]}
            if denied:
                result["web_quota_notice"] = denied[0]
            return result


def execute(sid, tid, question, history):
    try:
        try:
            result = run_agent(question, history)
        except Exception:
            result = {"question": question, "revision": REVISION, "status": "error",
                      "answer": "本轮执行失败，请检查服务端模型与只读数据库连接后重试。"}
        store().finish(sid, tid, result)
        return {"id": tid, "status": result.get("status")}
    finally:
        with gate:
            active.discard(sid)


@app.post("/api/sessions/{sid}/turns")
async def ask(sid: str, body: Question):
    require_session(sid)
    if not os.getenv("DEEPSEEK_API_KEY"):
        raise HTTPException(503, "请在服务端配置 DEEPSEEK_API_KEY 后再开始问数。")
    with gate:
        if sid in active:
            raise HTTPException(409, "本会话正在执行，请等待当前问题完成。")
        if len(active) >= 3:
            raise HTTPException(429, "工作台正在处理其他分析，请稍后重试。")
        if access.code:
            access.quotas.apply("model", 86400, access.model_limit, consume=False)
            access.quotas.apply("turns", 3600, access.turn_limit)
        history = [t["result"] for t in store().turns(sid) if t["result"]]
        tid = store().begin(sid, body.question)
        active.add(sid)
        future = pool.submit(execute, sid, tid, body.question, history)

    async def stream():
        yield dump({"type": "accepted", "id": tid}) + "\n"
        task = asyncio.wrap_future(future)
        while not task.done():
            await asyncio.wait({task}, timeout=3)
            if not task.done():
                yield dump({"type": "running", "id": tid}) + "\n"
        try:
            yield dump({"type": "saved", **task.result()}) + "\n"
        except Exception:
            yield dump({"type": "error", "message": "结果保存失败，请检查会话存储。"}) + "\n"

    return StreamingResponse(stream(), media_type="application/x-ndjson", headers={"X-Accel-Buffering": "no"})


dist = Path(__file__).resolve().parents[1] / "web/dist"
if dist.is_dir():
    app.mount("/", StaticFiles(directory=dist, html=True), name="workspace")
