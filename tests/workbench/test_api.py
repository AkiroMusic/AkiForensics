"""Workbench HTTP acceptance tests (Task 5)."""

from __future__ import annotations

import io
import subprocess
import sys
import tempfile
import time
import unittest
import uuid
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "src"))
sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "tests"))

TOKEN = "test-session-token"
BASE = "http://127.0.0.1:8765"


class ApiTestCase(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.data = Path(self._tmp.name)
        from pydantic import SecretStr
        from fastapi.testclient import TestClient
        from akiforensics.workbench.app import create_app
        from akiforensics.workbench.models import WorkbenchSettings

        settings = WorkbenchSettings(data_dir=self.data,
                                     session_token=SecretStr(TOKEN))
        self.app = create_app(settings)
        self.client = TestClient(self.app, base_url=BASE,
                                 headers={"X-Aki-Session": TOKEN})
        self.client.__enter__()

    def tearDown(self):
        self.client.__exit__(None, None, None)
        self._tmp.cleanup()

    def _audio_bytes(self, duration=30.0):
        import fixtures as fx
        noise = fx.render_band_noise(self.data / "tmp_noise.wav",
                                     cutoff_hz=20500, dur=duration)
        flac = fx.wav_to_flac(noise, self.data / "tmp_audio.flac")
        return flac.read_bytes()

    def _import(self, duration=30.0):
        return self.client.post("/api/cases",
                                files={"file": ("item.flac",
                                                self._audio_bytes(duration),
                                                "audio/flac")},
                                data={"request_id": str(uuid.uuid4()),
                                      "mode": "investigation"})


class ImportFlowTests(ApiTestCase):
    def test_import_analysis_poll_and_resume(self):
        from akiforensics.workbench.jobs import JobRunner
        import json as _json
        import uuid as _uuid

        def fake_executor(job_id, payload, stage):
            stage("probe")
            stage("measure")
            return {"run": {
                "run_id": str(_uuid.uuid4()), "job_id": str(job_id),
                "source_id": payload["source"]["id"],
                "source_sha256": payload["source"]["sha256"],
                "config_sha256": "c" * 64,
                "versions": {"thresholds": "v0-n1.1"},
                "metrics": {"spectral": {"cutoff_hz": 20500.0}},
                "legacy_assessment": {"verdict": "DELIVERY_CHAIN_ANOMALY",
                                      "legs": {"spectral": {"verdict":
                                                "lossy_source_fingerprint"}}},
                "plot_artifact_ids": [], "candidate_scopes": []},
                "artifacts": []}

        self.app.state.runner.executor = fake_executor
        r = self._import()
        self.assertEqual(r.status_code, 200, r.text)
        snap = r.json()
        self.assertEqual(snap["status"], "imported")
        case_id = snap["case_id"]

        r = self.client.post(f"/api/cases/{case_id}/analysis", json={
            "context": {"expected_revision": 0,
                        "request_id": str(uuid.uuid4())}})
        self.assertEqual(r.status_code, 200, r.text)
        job_id = r.json()["job_id"]
        deadline = time.time() + 30
        job = None
        while time.time() < deadline:
            job = self.client.get(f"/api/jobs/{job_id}").json()
            if job["state"] in ("succeeded", "failed"):
                break
            time.sleep(0.05)
        self.assertEqual(job["state"], "succeeded", job)

        head = self.client.get(f"/api/cases/{case_id}").json()
        self.assertEqual(head["revision"], 1)
        self.assertEqual(head["status"], "ready")

        # "resume": a new app over the same data dir sees the same head
        from fastapi.testclient import TestClient
        from akiforensics.workbench.app import create_app
        from akiforensics.workbench.models import WorkbenchSettings
        from pydantic import SecretStr
        app2 = create_app(WorkbenchSettings(
            data_dir=self.data, session_token=SecretStr(TOKEN)))
        with TestClient(app2, base_url=BASE,
                        headers={"X-Aki-Session": TOKEN}) as c2:
            again = c2.get(f"/api/cases/{case_id}").json()
            self.assertEqual(again["revision"], 1)
            self.assertEqual(again["analysis"]["legacy_assessment"]["verdict"],
                             "DELIVERY_CHAIN_ANOMALY")


class SecurityTests(ApiTestCase):
    def test_absent_session_token_denied(self):
        from fastapi.testclient import TestClient
        bare = TestClient(self.app, base_url=BASE)
        self.assertEqual(bare.get("/api/cases").status_code, 401)
        self.assertEqual(bare.post("/api/cases/x/analysis", json={}).status_code,
                         401)

    def test_foreign_host_origin_denied(self):
        from fastapi.testclient import TestClient
        evil = TestClient(self.app, base_url="http://evil.example",
                          headers={"X-Aki-Session": TOKEN})
        self.assertEqual(evil.get("/api/cases").status_code, 403)
        origin = self.client.get("/api/cases",
                                 headers={"Origin": "https://evil.example"})
        self.assertEqual(origin.status_code, 403)

    def test_artifact_route_cannot_read_arbitrary_paths(self):
        r = self.client.get(f"/api/artifacts/{uuid.uuid4()}/content")
        self.assertEqual(r.status_code, 404)

    def test_api_never_returns_saved_key(self):
        r = self.client.put("/api/settings/provider", json={
            "base_url": "https://api.example.test/v1", "model_id": "m",
            "api_key": "sk-very-secret"})
        self.assertEqual(r.status_code, 200, r.text)
        self.assertNotIn("sk-very-secret", r.text)
        got = self.client.get("/api/settings/provider")
        self.assertNotIn("sk-very-secret", got.text)

    def test_api_errors_are_actionable(self):
        r = self.client.post(f"/api/cases/{uuid.uuid4()}/analysis", json={
            "context": {"expected_revision": 0,
                        "request_id": str(uuid.uuid4())}})
        self.assertEqual(r.status_code, 404)
        self.assertEqual(r.json()["error"], "case_not_found")
        bad = self.client.post("/api/cases", files={
            "file": ("x.flac", b"not audio", "audio/flac")},
            data={"request_id": str(uuid.uuid4())})
        self.assertEqual(bad.status_code, 422)
        self.assertIn("message", bad.json())


class SideEffectTests(unittest.TestCase):
    def test_app_import_has_no_database_or_network_side_effects(self):
        with tempfile.TemporaryDirectory() as tmp:
            code = ("import akiforensics.workbench.app as m;"
                    "import pathlib,sys;"
                    "bad=[p.name for p in pathlib.Path('.').iterdir()];"
                    "print(','.join(bad))")
            env = {"PYTHONPATH": str(Path(__file__).resolve().parents[2] / "src")}
            import os
            full_env = {**os.environ, **env}
            out = subprocess.run([sys.executable, "-c", code], cwd=tmp,
                                 capture_output=True, text=True,
                                 env=full_env, timeout=120)
            self.assertEqual(out.returncode, 0, out.stderr[-800:])
            self.assertEqual(out.stdout.strip(), "")


if __name__ == "__main__":
    unittest.main()
