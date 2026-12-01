"""Web perimeter and model-budget regressions with temporary state and no external network."""
import os
import tempfile
import unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from unittest.mock import patch

import httpx
from fastapi import HTTPException
from fastapi.testclient import TestClient

from web_api import app as api
from web_api.access import WorkspaceAccess, Quotas, origin_of


class AccessTests(unittest.TestCase):
    public = "https://demo.example.org"
    code = "local-regression-code"

    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        env = patch.dict(os.environ, {
            "CHATBI_WEB_PUBLIC_ORIGINS": self.public, "CHATBI_WEB_HOSTS": "",
            "CHATBI_WEB_TRUSTED_PROXIES": "127.0.0.1", "CHATBI_DEMO_ACCESS_CODE": self.code,
            "CHATBI_WEB_SESSION_DB": str(self.root / "turns.db"),
            "CHATBI_WEB_QUOTA_DB": str(self.root / "quota.db"),
            "CHATBI_WEB_TURNS_PER_HOUR": "1", "CHATBI_WEB_MODEL_CALLS_PER_DAY": "2",
            "DEEPSEEK_API_KEY": "test-fixture",
        })
        env.start()
        self.addCleanup(env.stop)
        self.access = WorkspaceAccess(self.root)
        swap = patch.object(api, "access", self.access)
        swap.start()
        self.addCleanup(swap.stop)
        api.store.cache_clear()
        self.addCleanup(api.store.cache_clear)
        self.client = TestClient(api.app, base_url=self.public, client=("127.0.0.1", 1000),
                                 headers={"Host": "127.0.0.1:8765", "X-Forwarded-Proto": "https"})
        self.addCleanup(self.client.close)

    def login(self):
        return self.client.post("/access", headers={"Origin": self.public}, data={"code": self.code},
                                follow_redirects=False)

    def test_tunnel_login_and_stream(self):
        self.assertEqual(self.client.get("/api/reports").status_code, 401)
        auth = self.login()
        self.assertEqual(auth.status_code, 303)
        cookie = auth.headers["set-cookie"].lower()
        for attr in ("secure", "httponly", "samesite=strict"):
            self.assertIn(attr, cookie)
        self.assertEqual(self.client.get("/api/status").status_code, 200)
        sid = self.client.post("/api/sessions", headers={"Origin":self.public}).json()["id"]
        with patch.object(api, "run_agent", return_value={"status":"success","answer":"ok"}):
            turn = self.client.post(f"/api/sessions/{sid}/turns", headers={"Referer": self.public + "/"},
                                    json={"question":"test"})
            self.assertIn('"saved"', turn.text)
            denied = self.client.post(f"/api/sessions/{sid}/turns", headers={"Origin":self.public},
                                      json={"question":"test"})
        self.assertEqual(denied.status_code, 429)
        self.assertIn("retry-after", denied.headers)
        self.assertEqual(len(api.store().turns(sid)), 1)

    def test_origin_host_and_peer_rules(self):
        self.assertEqual(self.login().status_code, 303)
        for headers in ({}, {"Origin":"null"}, {"Origin":"https://other.example.org"},
                        {"Origin":self.public, "Referer":"https://other.example.org/"},
                        {"Origin":self.public, "Host":"other.example.org"},
                        {"Origin":self.public, "X-Forwarded-Host":"other.example.org"},
                        {"Origin":self.public, "X-Forwarded-Proto":"http"}):
            self.assertEqual(self.client.post("/api/sessions", headers=headers).status_code, 403)
        remote = TestClient(api.app, base_url=self.public, client=("192.0.2.1", 1000))
        self.addCleanup(remote.close)
        res = remote.get("/api/status", headers={"X-Forwarded-Proto":"https"})
        self.assertEqual(res.status_code,403)
        self.assertEqual(self.client.get("/api/status", headers={"X-Forwarded-Host":"demo.example.org"}).status_code,200)

    def test_local_login_and_ticket_audience(self):
        local = TestClient(api.app, base_url="http://127.0.0.1:8765", client=("127.0.0.1", 1000))
        self.addCleanup(local.close)
        self.assertEqual(local.get("/api/status").status_code, 401)
        auth = local.post("/access", headers={"Origin":"http://127.0.0.1:8765"}, data={"code":self.code},
                          follow_redirects=False)
        self.assertEqual(auth.status_code, 303)
        self.assertNotIn("; secure", auth.headers["set-cookie"].lower())
        self.assertEqual(local.get("/api/status").status_code, 200)
        self.assertFalse(self.access.authorized(auth.cookies["chatbi_demo"], {self.public}))

    def test_quota_atomic_and_persistent(self):
        def take(_):
            try:
                Quotas(self.access.quotas.path).apply("model", 86400, 2)
                return 1
            except HTTPException as exc:
                self.assertEqual(exc.status_code, 429)
                return 0
        with ThreadPoolExecutor(max_workers=6) as pool:
            self.assertEqual(sum(pool.map(take, range(9))), 2)
        with self.assertRaises(HTTPException):
            WorkspaceAccess(self.root).quotas.apply("model", 86400, 2, consume=False)

    def test_model_transport_meter(self):
        sent = []
        def transport(req):
            sent.append(req.url.path)
            return httpx.Response(200, json={"choices":[],"model":"test","object":"chat.completion"})
        original_client = httpx.Client
        def client_factory(**kwargs):
            return original_client(transport=httpx.MockTransport(transport), **kwargs)
        class MeterTestAgent:
            def __init__(self, client, *args, **kwargs):
                self.client = client
            def run(self, question, history):
                for _ in range(3):
                    self.client.chat.completions.create(model="test", messages=[{"role":"user","content":"test"}])
        with patch.object(api, "HTTPClient", side_effect=client_factory), patch.object(api,"MainAgent",MeterTestAgent):
            result = api.run_agent("test", [])
        self.assertEqual(sent, ["/chat/completions"] * 2)
        self.assertEqual(result["status"], "error")
        self.assertIn("额度", result["web_quota_notice"])

    def test_login_limits_and_settings(self):
        for _ in range(30):
            self.access.quotas.apply("login",600,30)
        self.assertEqual(self.login().status_code,429)
        for origin in ("https://*.example.org","https://user@demo.example.org","https://demo.example.org/path"):
            with self.assertRaises(ValueError):
                origin_of(origin)
        with patch.dict(os.environ,{"CHATBI_DEMO_ACCESS_CODE":""}):
            with self.assertRaises(ValueError):
                WorkspaceAccess(self.root)
