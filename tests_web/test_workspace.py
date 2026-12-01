"""Run with python -B -m unittest discover -s tests_web. No model or MySQL calls."""
import json
import os
import tempfile
import threading
import unittest
from pathlib import Path
from unittest.mock import patch

from fastapi.testclient import TestClient
from web_api import app as api
from src.chatbi_main_agent import REVISION


class WorkspaceTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.env = patch.dict(os.environ, {"CHATBI_WEB_SESSION_DB": str(Path(self.temp.name) / "test.sqlite3"),
                                          "DEEPSEEK_API_KEY": "unit-test-only-key"})
        self.env.start()
        api.store.cache_clear()
        with patch.dict(os.environ, {"CHATBI_WEB_PUBLIC_ORIGINS": "", "CHATBI_WEB_HOSTS": "",
                                    "CHATBI_DEMO_ACCESS_CODE": "", "CHATBI_WEB_TRUSTED_PROXIES": ""}):
            access_patch = patch.object(api, "access", api.WorkspaceAccess(Path(self.temp.name)))
        access_patch.start()
        self.addCleanup(access_patch.stop)
        self.client = TestClient(api.app, base_url="http://localhost", client=("127.0.0.1", 32000))
        self.addCleanup(self.temp.cleanup)
        self.addCleanup(self.env.stop)
        self.addCleanup(api.store.cache_clear)
        self.addCleanup(self.client.close)

    def test_history_stream_report_and_trace(self):
        sid = self.client.post("/api/sessions").json()["id"]
        calls = []
        def runner(q, history):
            calls.append(len(history))
            return {"revision": REVISION, "question": q, "answer": q, "status": "partial",
                    "trace": [{"tool": "test", "api_key": "private"}],
                    "conclusion_verification": {"status": "incomplete"}}
        with patch.object(api, "run_agent", runner):
            for q in ["第一轮", "第二轮"]:
                res = self.client.post(f"/api/sessions/{sid}/turns", json={"question": q})
                self.assertEqual(res.status_code, 200)
                records = [json.loads(line) for line in res.text.splitlines()]
                self.assertEqual(records[0]["type"], "accepted")
                self.assertEqual(records[-1]["type"], "saved")
        self.assertEqual(calls, [0, 1])
        turns = self.client.get(f"/api/sessions/{sid}/turns").json()
        self.assertEqual(len(turns), 2)
        report = self.client.get("/api/reports/" + turns[-1]["id"]).json()["result"]
        self.assertTrue(report["warnings"])
        self.assertEqual(report["trace"], [{"tool": "test"}])
        self.assertEqual(len(self.client.get("/api/reports").json()), 2)

    def test_contracts_and_sources(self):
        self.assertEqual(len(self.client.get("/api/metrics").json()["metrics"]), 25)
        data = self.client.get("/api/evaluations").json()
        self.assertEqual(len(data["e2"]), 6)
        self.assertEqual(data["e2_meta"]["n_recorded"], 1080)
        self.assertIsNone(next(r for r in data["e2"] if r["method"] == "M3")["mean_all_token"])
        self.assertEqual(len(data["e4"]), 4)
        self.assertNotEqual(data["current_revision"], data["e2_revision"])
        self.assertEqual(self.client.get("/api/dashboard?start=2018-07&end=2018-01").status_code, 422)
        self.assertEqual(self.client.get("/api/reports/missing").status_code, 404)

    def test_concurrent_turn_rejected(self):
        sid = self.client.post("/api/sessions").json()["id"]
        started, release = threading.Event(), threading.Event()
        def runner(q, history):
            started.set()
            release.wait(5)
            return {"question": q, "status": "success", "answer": "done"}
        def submit():
            return self.client.post(f"/api/sessions/{sid}/turns", json={"question": "Q"})
        with patch.object(api, "run_agent", runner):
            worker = threading.Thread(target=submit)
            worker.start()
            try:
                self.assertTrue(started.wait(5))
                self.assertEqual(submit().status_code, 409)
            finally:
                release.set()
                worker.join(10)
        self.assertEqual(len(api.store().turns(sid)), 1)

    def test_errors_and_redaction(self):
        self.assertEqual(self.client.post("/api/sessions", headers={"Origin":"https://other.invalid"}).status_code, 403)
        sid = self.client.post("/api/sessions").json()["id"]
        path = f"/api/sessions/{sid}/turns"
        self.assertEqual(self.client.post(path, json={"question": " "}).status_code, 422)
        with patch.dict(os.environ, {"DEEPSEEK_API_KEY": ""}):
            self.assertEqual(self.client.post(path, json={"question": "你好"}).status_code, 503)
        with patch.object(api, "run_agent", side_effect=RuntimeError("private-config")):
            response = self.client.post(path, json={"question": "unit-test-only-key"})
        self.assertEqual(json.loads(response.text.splitlines()[-1])["status"], "error")
        history = self.client.get(path)
        self.assertNotIn("unit-test-only-key", history.text)
        self.assertNotIn("private-config", history.text)
