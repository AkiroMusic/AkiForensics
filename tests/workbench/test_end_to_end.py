"""End-to-end HTTP test (Task 10): import → analysis → review → screenshot
→ consent → extraction → confirmation → export, with a fake provider
transport but real store, worker, artifacts and renders."""

from __future__ import annotations

import io
import json
import sys
import tempfile
import time
import unittest
import uuid
from pathlib import Path

import httpx
from PIL import Image

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "src"))
sys.path.insert(0, str(ROOT / "tests"))

TOKEN = "e2e-token"
BASE = "http://127.0.0.1:8765"


def _screenshot() -> bytes:
    buf = io.BytesIO()
    Image.new("RGB", (320, 200), "#101820").save(buf, format="PNG")
    return buf.getvalue()


def _fake_provider(request: httpx.Request) -> httpx.Response:
    body = json.loads(request.content.decode("utf-8"))
    joined = json.dumps(body)
    assert ".flac" not in joined  # no audio path ever leaves
    content = {
        "tool_version": "RX 12.1",
        "settings_seen": {"fft_size": 8192, "window": "hann"},
        "observations": [{
            "feature": "hf_boundary", "outcome": "value",
            "value": 20500.0, "unit": "Hz", "channel": "left",
            "source_index": 0,
            "region": {"x": 0.2, "y": 0.2, "width": 0.3, "height": 0.3},
        }, {
            "feature": "hf_boundary", "outcome": "unreadable",
            "source_index": 0, "note": "right channel label cut off",
        }],
        "issues": [],
    }
    return httpx.Response(200, json={"choices": [{"message": {
        "content": json.dumps(content)}}]})


class EndToEndTests(unittest.TestCase):
    def setUp(self):
        from fastapi.testclient import TestClient
        from pydantic import SecretStr
        from akiforensics.workbench.app import create_app
        from akiforensics.workbench.models import WorkbenchSettings

        self._tmp = tempfile.TemporaryDirectory()
        self.data = Path(self._tmp.name)
        app = create_app(WorkbenchSettings(
            data_dir=self.data, session_token=SecretStr(TOKEN)),
            ai_transport_factory=lambda: httpx.MockTransport(_fake_provider))
        self.client = TestClient(app, base_url=BASE,
                                 headers={"X-Aki-Session": TOKEN})
        self.client.__enter__()
        self.app = app

    def tearDown(self):
        self.client.__exit__(None, None, None)
        self._tmp.cleanup()

    def _import(self):
        import fixtures as fx
        noise = fx.render_band_noise(self.data / "n.wav", cutoff_hz=20500,
                                     dur=30.0)
        flac = fx.wav_to_flac(noise, self.data / "i.flac")
        res = self.client.post("/api/cases", files={
            "file": ("i.flac", flac.read_bytes(), "audio/flac")},
            data={"request_id": str(uuid.uuid4())})
        self.assertEqual(res.status_code, 200, res.text)
        return res.json()

    def _wait(self, job_id):
        deadline = time.time() + 120
        while time.time() < deadline:
            job = self.client.get(f"/api/jobs/{job_id}").json()
            if job["state"] in ("succeeded", "failed"):
                return job
            time.sleep(0.1)
        self.fail("job did not finish")

    def test_whole_investigation_path(self):
        case = self._import()
        cid = case["case_id"]
        job = self.client.post(f"/api/cases/{cid}/analysis", json={
            "context": {"expected_revision": 0,
                        "request_id": str(uuid.uuid4())}})
        self.assertEqual(job.status_code, 200, job.text)
        self.assertEqual(self._wait(job.json()["job_id"])["state"], "succeeded")

        head = self.client.get(f"/api/cases/{cid}").json()
        self.assertEqual(head["revision"], 1)
        offer = self.client.get(f"/api/cases/{cid}/offer").json()["offer"]
        self.assertIsNotNone(offer)

        snap = self.client.post(f"/api/cases/{cid}/review-tasks", json={
            "context": {"expected_revision": 1,
                        "request_id": str(uuid.uuid4())},
            "finding_id": offer["finding_id"]}).json()
        task_id = snap["active_task_id"]
        view = self.client.get(f"/api/tasks/{task_id}/operator").json()
        self.assertNotIn("cutoff", json.dumps(view))

        rev = snap["revision"]
        snap = self.client.post(f"/api/tasks/{task_id}/advance", json={
            "context": {"expected_revision": rev,
                        "request_id": str(uuid.uuid4())},
            "action": "prepared"}).json()
        rev = snap["revision"]
        att = self.client.post(f"/api/tasks/{task_id}/artifacts",
                               files={"file": ("shot.png", _screenshot(),
                                               "image/png")},
                               data={"request_id": str(uuid.uuid4()),
                                     "expected_revision": str(rev),
                                     "kind": "screenshot"})
        self.assertEqual(att.status_code, 200, att.text)
        rev = att.json()["snapshot"]["revision"]
        artifact_id = att.json()["artifact"]["id"]

        consent = self.client.post(f"/api/tasks/{task_id}/consent", json={
            "artifact_ids": [artifact_id], "purposes": ["extraction"]})
        self.assertEqual(consent.status_code, 200, consent.text)

        # provider unconfigured -> actionable error, local data intact
        ext = self.client.post(f"/api/tasks/{task_id}/extractions", json={
            "context": {"expected_revision": rev,
                        "request_id": str(uuid.uuid4())},
            "consent_id": consent.json()["consent_id"]})
        self.assertEqual(ext.status_code, 424)
        self.assertIn("provider", ext.json()["error"])

        # configure provider, retry extraction
        from pydantic import SecretStr
        profile = self.app.state.settings_store.save_provider(
            uuid.uuid4(), "https://api.example.test/v1", "vision",
            SecretStr("sk-test"), image_capability="supported")
        ext = self.client.post(f"/api/tasks/{task_id}/extractions", json={
            "context": {"expected_revision": rev,
                        "request_id": str(uuid.uuid4())},
            "consent_id": consent.json()["consent_id"]})
        self.assertEqual(ext.status_code, 200, ext.text)
        draft_id = ext.json()["draft_id"]
        rev = ext.json()["snapshot"]["revision"]

        draft = self.client.get(f"/api/tasks/{task_id}/draft").json()
        self.assertEqual(draft["model_trace"]["provider"],
                         "https://api.example.test/v1")
        self.assertEqual(len(draft["observations"]), 2)

        confirm = self.client.post(f"/api/tasks/{task_id}/confirm", json={
            "context": {"expected_revision": rev,
                        "request_id": str(uuid.uuid4())},
            "draft_id": draft_id,
            "accepted_observation_ids": [
                draft["observations"][0]["observation_id"]],
            "unknown_observation_ids": [
                draft["observations"][1]["observation_id"]]})
        self.assertEqual(confirm.status_code, 200, confirm.text)
        final = confirm.json()
        self.assertEqual(len(final["evidence"]), 1)
        self.assertEqual(len(final["evidence"][0]["observations"]), 2)
        self.assertEqual(final["comparisons"][0]["result"], "not_comparable")
        self.assertIsNotNone(final["assessment"])

        export = self.client.post(f"/api/cases/{cid}/exports", json={
            "context": {"expected_revision": final["revision"],
                        "request_id": str(uuid.uuid4())},
            "case_revision": final["revision"]})
        self.assertEqual(export.status_code, 200, export.text)
        ref = export.json()
        html = self.client.get(
            f"/api/exports/{ref['export_id']}/download?format=html")
        self.assertEqual(html.status_code, 200)
        manifest = self.client.get(
            f"/api/exports/{ref['export_id']}/download?format=manifest")
        payload = json.loads(manifest.text)
        self.assertEqual(payload["case_revision"], final["revision"])
        self.assertEqual(len(payload["files"]), 2)
        # duplicate confirm is rejected, evidence unchanged
        again = self.client.post(f"/api/tasks/{task_id}/confirm", json={
            "context": {"expected_revision": final["revision"],
                        "request_id": str(uuid.uuid4())},
            "draft_id": draft_id,
            "accepted_observation_ids": [
                draft["observations"][0]["observation_id"]]})
        self.assertEqual(again.status_code, 409)


if __name__ == "__main__":
    unittest.main()
