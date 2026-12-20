"""Review submission tests (Task 8): drafts, confirmation, evidence integrity."""

from __future__ import annotations

import sys
import tempfile
import unittest
import uuid
from datetime import datetime, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "src"))

from akiforensics.workbench.models import (ArtifactRegion,  # noqa: E402
                                           ConfirmDraft, MutationContext,
                                           Observation, ObservationDraft)

ANALYSIS_LEGS = {"spectral": {"verdict": "lossy_source_fingerprint"},
                 "beatgrid": {"verdict": "timing_variation"},
                 "metadata": {"verdict": "clean"}}


def _snapshot_with_analysis(case_id):
    import uuid as _uuid
    from akiforensics.workbench.models import (AnalysisRun, CaseVersions,
                                               MeasurementScope, SourceAsset,
                                               CaseSnapshot)
    import datetime as dt
    now = dt.datetime.now(dt.timezone.utc)
    source = SourceAsset(id=_uuid.uuid4(), sha256="a" * 64, bytes=100,
                         display_name="item.wav", artifact_id=_uuid.uuid4(),
                         format="wav", sample_rate=44100, channels=2,
                         channel_layout="stereo", duration_s=10.0)
    run = AnalysisRun(
        run_id=_uuid.uuid4(), job_id=_uuid.uuid4(), source_id=source.id,
        source_sha256=source.sha256, config_sha256="c" * 64,
        versions={"thresholds": "v0-n1.1"},
        metrics={"spectral": {"cutoff_hz": 20100.0}},
        legacy_assessment={"verdict": "AI_EVIDENCE_CONVERGENT",
                           "legs": ANALYSIS_LEGS},
        plot_artifact_ids=[],
        candidate_scopes=[MeasurementScope(
            source_asset_id=source.id, start_sample=0, end_sample=44100,
            sample_rate=44100, channel_selector="mono",
            algorithm="spectral_cutoff", version="0.4.0",
            fft_size=8192, window="hann")])
    return CaseSnapshot(
        case_id=case_id, revision=0, mode="investigation", status="ready",
        source=source, analysis=run, tasks=[], evidence=[], comparisons=[],
        assessment=None,
        versions=CaseVersions(software="0.4.0", thresholds="v0-n1.1",
                              evidence_model="3", workbench_schema=1,
                              review_protocol=2, prompt_revision="p1"),
        active_task_id=None, created_at=now, updated_at=now)


class FakeGateway:
    def __init__(self, observations, issues=None):
        self.observations = observations
        self.issues = issues or []

    def extract(self, request, consent, *, operator_view, task_interval_s, mode):
        from akiforensics.workbench.models import ExtractionEnvelope
        draft = ObservationDraft(
            draft_id=uuid.uuid4(), task_id=request.task_id,
            case_revision=request.case_revision,
            artifact_ids=list(request.artifact_ids),
            observations=self.observations, settings={"fft_size": 8192},
            issues=list(self.issues),
            model_trace={"provider": "fake", "model": "m",
                         "prompt_revision": "p1", "attempts": 1},
            created_at=datetime.now(timezone.utc))
        return ExtractionEnvelope(draft=draft, model_trace=draft.model_trace)


def _obs(oid, *, value=20100.0, channel="left", outcome="value", note=""):
    return Observation(
        observation_id=oid, feature="hf_boundary", outcome=outcome,
        value=value if outcome == "value" else None,
        unit="Hz" if outcome == "value" else None,
        reading_method="screen_display",
        source_artifact_id=uuid.uuid4(),
        region=ArtifactRegion(x=0.1, y=0.1, width=0.2, height=0.2),
        channel=channel, note=note or None)


class ReviewSubmissionTests(unittest.TestCase):
    def setUp(self):
        from akiforensics.workbench.artifacts import ArtifactStore
        from akiforensics.workbench.service import CaseService
        from akiforensics.workbench.store import CaseStore
        self._tmp = tempfile.TemporaryDirectory()
        self.data = Path(self._tmp.name)
        self.case_id = uuid.uuid4()
        self.store = CaseStore(self.data)
        self.arts = ArtifactStore(self.data)
        self.store.create_case(self.case_id,
                               _snapshot_with_analysis(self.case_id),
                               "investigation", uuid.uuid4(), "p0" * 8)
        self.svc = CaseService(self.store, self.arts)

    def tearDown(self):
        self._tmp.cleanup()

    def _ctx(self, revision):
        return MutationContext(expected_revision=revision,
                              request_id=uuid.uuid4())

    def _new_task(self):
        head = self.store.get(self.case_id)
        snap = self.svc.create_review(self.case_id, self._ctx(head.revision),
                                      "hf_boundary")
        task = next(t for t in snap.tasks
                    if t.task_id == snap.active_task_id)
        return snap, task

    def _attach(self, task_id, revision):
        ref = self.arts.ingest(
            __import__("io").BytesIO(b'{"observations": []}'),
            self.case_id, "measurement_json", "sheet.json")
        return self.svc.attach_material(task_id, self._ctx(revision), ref.id), ref

    def _extract(self, snap, task_id, gateway):
        art = self.store.get(self.case_id)
        refs = [a for a in [] ]  # artifact ids come from materials table
        from akiforensics.workbench.store import connect
        conn = connect(self.data)
        rows = conn.execute("SELECT id FROM artifacts WHERE case_id=?",
                            (str(self.case_id),)).fetchall()
        conn.close()
        artifact_ids = [uuid.UUID(r["id"]) for r in rows]
        consent = self.svc.create_consent(task_id, artifact_ids,
                                          ["extraction"])
        snap2 = self.svc.request_extraction(task_id, self._ctx(snap.revision),
                                            consent.consent_id, gateway)
        return snap2, artifact_ids

    def test_draft_is_not_evidence_before_confirmation(self):
        snap, task = self._new_task()
        snap, _ = self._attach(task.task_id, snap.revision)
        gw = FakeGateway([_obs("o1", channel="mono")])
        snap, ids = self._extract(snap, task.task_id, gw)
        self.assertEqual(len(snap.evidence), 0)
        draft_ids = [t for t in snap.tasks if t.task_id == task.task_id]
        self.assertEqual(draft_ids[0].state, "needs_confirmation")
        # draft exists in the draft store, not in the snapshot
        from akiforensics.workbench.store import connect
        conn = connect(self.data)
        n = conn.execute("SELECT COUNT(*) c FROM drafts").fetchone()["c"]
        conn.close()
        self.assertEqual(n, 1)

    def test_batch_accept_creates_traceable_evidence(self):
        snap, task = self._new_task()
        snap, _ = self._attach(task.task_id, snap.revision)
        gw = FakeGateway([_obs("o1", channel="mono"),
                          _obs("o2", channel="right", value=20200.0)])
        snap, _ = self._extract(snap, task.task_id, gw)
        from akiforensics.workbench.store import connect
        conn = connect(self.data)
        draft_id = conn.execute("SELECT draft_id FROM drafts").fetchone()["draft_id"]
        conn.close()
        cmd = ConfirmDraft(context=self._ctx(snap.revision),
                           draft_id=uuid.UUID(draft_id),
                           accepted_observation_ids=["o1", "o2"])
        snap = self.svc.confirm_draft(task.task_id, cmd)
        self.assertEqual(len(snap.evidence), 1)
        ev = snap.evidence[0]
        self.assertEqual(len(ev.observations), 2)
        for o in ev.observations:
            self.assertEqual(o.reading_method, "screen_display")
            self.assertIsNotNone(o.region)
            self.assertIsNotNone(o.source_artifact_id)
        self.assertEqual(snap.tasks[0].state, "submitted")
        self.assertIsNotNone(snap.assessment)
        self.assertEqual(snap.assessment.version, 1)

    def test_unknown_does_not_equal_no_anomaly(self):
        snap, task = self._new_task()
        snap, _ = self._attach(task.task_id, snap.revision)
        gw = FakeGateway([_obs("o1", channel="mono")])
        snap, _ = self._extract(snap, task.task_id, gw)
        from akiforensics.workbench.store import connect
        conn = connect(self.data)
        draft_id = conn.execute("SELECT draft_id FROM drafts").fetchone()["draft_id"]
        conn.close()
        cmd = ConfirmDraft(context=self._ctx(snap.revision),
                           draft_id=uuid.UUID(draft_id),
                           accepted_observation_ids=[],
                           unknown_observation_ids=["o1"])
        snap = self.svc.confirm_draft(task.task_id, cmd)
        obs = snap.evidence[0].observations[0]
        self.assertEqual(obs.outcome, "unreadable")
        self.assertIsNone(obs.value)
        self.assertIn("unknown", obs.note or "")
        self.assertEqual(snap.assessment.status, "insufficient")

    def test_wrong_file_channel_or_selection_is_flagged(self):
        snap, task = self._new_task()
        snap, _ = self._attach(task.task_id, snap.revision)
        gw = FakeGateway([_obs("o1", channel="left")])
        snap, _ = self._extract(snap, task.task_id, gw)
        from akiforensics.workbench.store import connect
        conn = connect(self.data)
        draft_id = conn.execute("SELECT draft_id FROM drafts").fetchone()["draft_id"]
        conn.close()
        cmd = ConfirmDraft(context=self._ctx(snap.revision),
                           draft_id=uuid.UUID(draft_id),
                           accepted_observation_ids=["o1"])
        snap = self.svc.confirm_draft(task.task_id, cmd)
        self.assertEqual(len(snap.comparisons), 1)
        comp = snap.comparisons[0]
        self.assertEqual(comp.result, "not_comparable")
        self.assertEqual(comp.strength, "indicative")
        self.assertIn("channel", comp.reason)

    def test_duplicate_confirm_adds_once(self):
        from akiforensics.workbench.service import WorkflowError
        snap, task = self._new_task()
        snap, _ = self._attach(task.task_id, snap.revision)
        gw = FakeGateway([_obs("o1", channel="mono")])
        snap, _ = self._extract(snap, task.task_id, gw)
        from akiforensics.workbench.store import connect
        conn = connect(self.data)
        draft_id = conn.execute("SELECT draft_id FROM drafts").fetchone()["draft_id"]
        conn.close()
        cmd = ConfirmDraft(context=self._ctx(snap.revision),
                           draft_id=uuid.UUID(draft_id),
                           accepted_observation_ids=["o1"])
        snap = self.svc.confirm_draft(task.task_id, cmd)
        with self.assertRaises(WorkflowError):
            self.svc.confirm_draft(task.task_id, ConfirmDraft(
                context=self._ctx(snap.revision),
                draft_id=uuid.UUID(draft_id),
                accepted_observation_ids=["o1"]))
        self.assertEqual(len(snap.evidence), 1)

    def test_stale_draft_cannot_overwrite_new_head(self):
        from akiforensics.workbench.service import WorkflowError
        snap, task = self._new_task()
        snap, _ = self._attach(task.task_id, snap.revision)
        gw = FakeGateway([_obs("o1", channel="mono")])
        snap, _ = self._extract(snap, task.task_id, gw)
        from akiforensics.workbench.store import connect
        conn = connect(self.data)
        draft_id = conn.execute("SELECT draft_id FROM drafts").fetchone()["draft_id"]
        conn.close()
        snap = self.svc.advance_task(task.task_id, self._ctx(snap.revision),
                                     "skip")
        with self.assertRaises(WorkflowError):
            self.svc.confirm_draft(task.task_id, ConfirmDraft(
                context=self._ctx(snap.revision),
                draft_id=uuid.UUID(draft_id),
                accepted_observation_ids=["o1"]))
        self.assertEqual(len(self.store.get(self.case_id).evidence), 0)

    def test_user_correction_preserves_original_model_draft(self):
        snap, task = self._new_task()
        snap, _ = self._attach(task.task_id, snap.revision)
        gw = FakeGateway([_obs("o1", channel="mono", value=20100.0)])
        snap, _ = self._extract(snap, task.task_id, gw)
        from akiforensics.workbench.store import connect
        conn = connect(self.data)
        row = conn.execute("SELECT draft_id FROM drafts").fetchone()
        conn.close()
        draft_id = row["draft_id"]
        cmd = ConfirmDraft(context=self._ctx(snap.revision),
                           draft_id=uuid.UUID(draft_id),
                           accepted_observation_ids=["o1"],
                           corrections={"o1": {"value": 20300.0,
                                               "unit": "Hz"}})
        snap = self.svc.confirm_draft(task.task_id, cmd)
        stored = self.svc.get_draft(uuid.UUID(draft_id))
        self.assertEqual(stored.observations[0].value, 20100.0)
        corrected = snap.evidence[0].observations[0]
        self.assertEqual(corrected.value, 20300.0)
        self.assertIn("operator correction", corrected.note or "")

    def test_model_and_tool_versions_are_recorded(self):
        snap, task = self._new_task()
        snap, _ = self._attach(task.task_id, snap.revision)
        gw = FakeGateway([_obs("o1", channel="mono")], issues=["tool_version: RX 12.1"])
        snap, _ = self._extract(snap, task.task_id, gw)
        from akiforensics.workbench.store import connect
        conn = connect(self.data)
        draft_id = conn.execute("SELECT draft_id FROM drafts").fetchone()["draft_id"]
        conn.close()
        draft = self.svc.get_draft(uuid.UUID(draft_id))
        self.assertTrue(any("RX 12.1" in i for i in draft.issues))
        self.assertEqual(draft.model_trace["prompt_revision"], "p1")


if __name__ == "__main__":
    unittest.main()
