"""Web perimeter for a single-workspace deployment. No model or business dependencies."""
import base64
import hashlib
import hmac
import ipaddress
import json
import os
import re
import secrets
import sqlite3
import time
from contextlib import closing
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

from fastapi import HTTPException, Request
from fastapi.responses import HTMLResponse, JSONResponse, RedirectResponse

LOCAL = {"localhost", "127.0.0.1", "::1"}
COOKIE = "chatbi_demo"
SESSION_SECONDS = 8 * 3600


def origin_of(value, *, referer=False):
    """Canonical web origin, rejecting ambiguous authorities and non-origin suffixes."""
    if not value or re.search(r"[\s\\,@#%\x00-\x1f]", value):
        raise ValueError("来源格式无效")
    parts = urlsplit(value)
    name = parts.hostname
    if parts.scheme not in {"http", "https"} or not name or not parts.netloc:
        raise ValueError("需要完整的 HTTP(S) 来源")
    if not referer and (parts.path not in {"", "/"} or parts.query or "?" in value):
        raise ValueError("来源不能包含路径或查询参数")
    if ":" in name:
        host = "[" + str(ipaddress.IPv6Address(name)) + "]"
    else:
        if not re.fullmatch(r"[a-z0-9](?:[a-z0-9.-]*[a-z0-9])?", name) or ".." in name:
            raise ValueError("域名无效")
        host = name
    port = parts.port
    if parts.netloc.lower() not in {host, f"{host}:{port}"}:
        raise ValueError("Host 格式无效")
    default_port = 443 if parts.scheme == "https" else 80
    return f"{parts.scheme}://{host}" + (f":{port}" if port is not None and port != default_port else "")


def entries(name):
    return [s.strip() for s in os.getenv(name, "").split(",") if s.strip()]


def limit(name, default):
    value = int(os.getenv(name, str(default)))
    if value < 1:
        raise ValueError(name + " 必须为正整数")
    return value


class Quotas:
    """Fixed UTC windows shared by visitors and durable across service restarts."""
    def __init__(self, path):
        self.path = Path(path)

    def apply(self, name, seconds, maximum, *, consume=True):
        now = int(time.time())
        window = now // seconds
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with closing(sqlite3.connect(self.path, timeout=5)) as db, db:
            db.execute("BEGIN IMMEDIATE")
            db.execute("CREATE TABLE IF NOT EXISTS quotas (name TEXT PRIMARY KEY, window INTEGER, used INTEGER)")
            row = db.execute("SELECT window,used FROM quotas WHERE name=?", (name,)).fetchone()
            used = row[1] if row and row[0] == window else 0
            if used >= maximum:
                raise HTTPException(429, {"login": "登录尝试达到上限，请稍后再试。",
                                          "turns": "本小时的演示问数额度已用完。",
                                          "model": "今日模型调用额度已用完。"}[name],
                                    headers={"Retry-After": str(seconds - now % seconds)})
            if consume:
                db.execute("INSERT OR REPLACE INTO quotas VALUES (?,?,?)", (name, window, used + 1))


class WorkspaceAccess:
    def __init__(self, root):
        origins = entries("CHATBI_WEB_PUBLIC_ORIGINS")
        origins.extend("https://" + host for host in entries("CHATBI_WEB_HOSTS"))
        self.public = {origin_of(o) for o in origins}
        if any(not o.startswith("https://") or urlsplit(o).hostname in LOCAL for o in self.public):
            raise ValueError("公网白名单必须使用具体的 HTTPS 公网来源")
        self.proxies = {ipaddress.ip_address(s) for s in entries("CHATBI_WEB_TRUSTED_PROXIES")}
        self.code = os.getenv("CHATBI_DEMO_ACCESS_CODE", "")
        if (self.public or self.code) and len(self.code) < 16:
            raise ValueError("演示模式需要至少 16 字符的 CHATBI_DEMO_ACCESS_CODE")
        self.key = secrets.token_bytes(32)
        self.instance = secrets.token_hex(12)
        self.quotas = Quotas(os.getenv("CHATBI_WEB_QUOTA_DB") or root / "data/chatbi_web_limits.sqlite3")
        self.turn_limit = limit("CHATBI_WEB_TURNS_PER_HOUR", 12)
        self.model_limit = limit("CHATBI_WEB_MODEL_CALLS_PER_DAY", 120)

    def expected_origins(self, request):
        headers = request.headers
        # Uvicorn must preserve the socket peer (--no-proxy-headers).
        peer = ipaddress.ip_address(request.client.host) if request.client else None
        host = headers.get("host", "")
        proxy = any(k in headers for k in ("forwarded", "x-forwarded-host", "x-forwarded-for",
                                          "x-forwarded-proto", "cf-connecting-ip", "cf-visitor"))
        for name in ("host", "origin", "referer", "x-forwarded-host", "x-forwarded-proto"):
            if len(headers.getlist(name)) > 1:
                raise ValueError("请求包含重复的来源信息")
        direct = origin_of(request.url.scheme + "://" + host)
        local = urlsplit(direct).hostname in LOCAL
        if not local and not any(urlsplit(direct).netloc == urlsplit(o).netloc for o in self.public):
            raise ValueError("Host 未列入工作台白名单")
        if not proxy:
            if local and peer and peer.is_loopback:
                return {direct}
            if direct in self.public:
                return {direct}
            raise ValueError("不接受此连接来源")
        if peer not in self.proxies or not self.public or headers.get("x-forwarded-proto") != "https":
            raise ValueError("代理或转发协议未经授权")
        # Forwarded and XFF never determine client identity, an exemption, or a budget bucket.
        forwarded_host = headers.get("x-forwarded-host")
        if forwarded_host or not local:
            public = origin_of("https://" + (forwarded_host or host))
            if public not in self.public or (not local and origin_of("https://" + host) != public):
                raise ValueError("代理公网 Host 未获授权")
            return {public}
        # cloudflared may overwrite Host and omit X-Forwarded-Host. Only an exact
        # configured Origin/Referer can mint a ticket; subsequent reads need that ticket.
        return self.public

    def ticket(self, origin):
        payload = json.dumps([origin, int(time.time()) + SESSION_SECONDS], separators=(",", ":")).encode()
        value = base64.urlsafe_b64encode(payload).decode()
        return value + "." + hmac.new(self.key, value.encode(), hashlib.sha256).hexdigest()

    def authorized(self, token, expected):
        try:
            value, signature = token.split(".")
            valid = hmac.new(self.key, value.encode("ascii"), hashlib.sha256).hexdigest()
            if not hmac.compare_digest(signature, valid):
                return False
            audience, expires = json.loads(base64.urlsafe_b64decode(value))
            return expires > time.time() and audience in expected
        except (AttributeError, ValueError, TypeError, UnicodeError):
            return False

    async def dispatch(self, request: Request, call_next):
        try:
            expected = self.expected_origins(request)
            origin = request.headers.get("origin")
            ref = request.headers.get("referer")
            source = origin_of(origin) if origin is not None else None
            if ref is not None:
                ref_origin = origin_of(ref, referer=True)
                if source and source != ref_origin:
                    raise ValueError("Origin 与 Referer 不匹配")
                source = ref_origin
            write = request.method not in {"GET", "HEAD", "OPTIONS"}
            if write and (request.headers.get("sec-fetch-site") == "cross-site" or
                          (source not in expected if source is not None else bool(self.code))):
                raise ValueError("仅接受同源工作台请求")
            audience = {source} if write and source else expected
        except (ValueError, UnicodeError):
            return JSONResponse({"detail": "仅接受同源工作台请求，请检查公网来源、Host 和可信代理配置。"},
                                status_code=403, headers={"Cache-Control": "no-store"})
        try:
            if self.code and request.url.path == "/access" and request.method == "POST":
                response = await self.login(request, source)
            elif self.code and not self.authorized(request.cookies.get(COOKIE), audience):
                if request.method == "GET" and request.url.path in {"/", "/access"}:
                    response = HTMLResponse(LOGIN.format(message=""), status_code=401)
                else:
                    response = JSONResponse({"detail": "请先使用演示访问码登录工作台。"}, status_code=401)
            elif request.url.path == "/access" and request.method == "GET":
                response = RedirectResponse("/", status_code=303)
            else:
                response = await call_next(request)
        except HTTPException as exc:
            if request.url.path == "/access":
                response = HTMLResponse(LOGIN.format(message=exc.detail), status_code=exc.status_code, headers=exc.headers)
            else:
                response = JSONResponse({"detail": exc.detail}, status_code=exc.status_code, headers=exc.headers)
        response.headers["Cache-Control"] = "private, no-store"
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["Referrer-Policy"] = "same-origin"
        response.headers["X-Frame-Options"] = "DENY"
        response.headers["X-ChatBI-Instance"] = self.instance
        return response

    async def login(self, request, origin):
        if request.headers.get("content-type", "").partition(";")[0] != "application/x-www-form-urlencoded":
            raise HTTPException(415, "请从工作台登录页面提交访问码。")
        body = bytearray()
        async for part in request.stream():
            if len(body) + len(part) > 2048:
                raise HTTPException(413, "登录请求过长。")
            body.extend(part)
        self.quotas.apply("login", 600, 30)
        try:
            codes = parse_qs(body.decode("utf-8"), max_num_fields=2).get("code", [])
        except ValueError:
            raise HTTPException(400, "登录请求格式无效。") from None
        if len(codes) != 1 or not hmac.compare_digest(codes[0].encode(), self.code.encode()):
            raise HTTPException(401, "访问码不正确，请重试。")
        response = RedirectResponse("/", status_code=303)
        response.set_cookie(COOKIE, self.ticket(origin), max_age=SESSION_SECONDS, httponly=True,
                            secure=origin.startswith("https://"), samesite="strict", path="/")
        return response


LOGIN = """<!doctype html><html lang="zh-CN"><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1"><title>演示访问 · ChatBI</title>
<style>*{{box-sizing:border-box}} body{{margin:0;background:#f1f5f5;color:#19333b;font:16px/1.6 system-ui,sans-serif;
display:grid;min-height:100vh;place-items:center}} main{{width:min(92vw,420px);padding:32px;background:white;border:1px solid #d5e2df;border-radius:8px}}
b{{color:#08745f}}h1{{font-size:24px}}input,button{{width:100%;padding:10px;margin:6px 0;font:inherit;border:1px solid #abc2bc;border-radius:5px}}
button{{background:#086854;color:white;cursor:pointer}}small{{color:#80521a}}</style>
<main><b>ChatBI</b><h1>进入演示工作台</h1><p>使用管理员提供的访问码登录。演示会话由获准访问的访客共享。</p>
<form method="post" action="/access"><label>演示访问码<input name="code" type="password" autocomplete="current-password" maxlength="256" required autofocus></label>
<small role="alert">{message}</small><button type="submit">进入工作台</button></form></main></html>"""
