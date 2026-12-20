"""Workflow tests (Task 4): one active task, skip/resume, projections, scope rules."""

from __future__ import annotations

import sys
import tempfile
import unittest
import uuid
from datetime import datetime, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "src"))

from tests.workbench.test_store import make_snapshot  # noqa: E402


def _analysis_snapshot(case_id, revision, *, wall=True, timing="timing_variation",
                       scopes=1):
    from akiforensics.workbench.models import (AnalysisRun, CaseSnapshot,
                                               MeasurementScope)
    base = make_snapshot(case_id, revision)
    legs = {"spectral": {"verdict": "lossy_source_fingerprint" if wall
                         else "no_anomaly_detected"},
            "beatgrid": {"verdict": timing},
            "metadata": {"verdict": "clean"}}
    verdict_name = ("AI_EVIDENCE_CONVERGENT" if wall and timing == "timing_variation"
                    else "QUANTIZED_PRODUCTION_CONSISTENT")
    run = AnalysisRun(
        run_id=uuid.uuid4(), job_id=uuid.uuid4(), source_id=base.source.id,
        source_sha256=base.source.sha256, config_sha256="c" * 64,
        versions={"thresholds": "v0-n1.1"},
        metrics={"spectral": {"cutoff_hz": 20100.0},
                 "beatgrid": {"residual_std_ms": 2.3}},
        legacy_assessment={"verdict": verdict_name, "legs": legs},
        plot_artifact_ids=[],
        candidate_scopes=[
            MeasurementScope(source_asset_id=base.source.id,
                             start_sample=0, end_sample=44100,
                             sample_rate=44100, channel_selector="mono",
                             algorithm="spectral_cutoff", version="0.4.0",
                             fft_size=8192, window="hann")
            for _ in range(scopes)])
    return base.model_copy(update={"analysis": run, "status": "ready"})


def _ctx(revision):
    from akiforensics.workbench.models import MutationContext
    return MutationContext(expected_revision=revision, request_id=uuid.uuid4())


class WorkflowTests(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.data = Path(self._tmp.name)
        from akiforensics.workbench.artifacts import ArtifactStore
        from akiforensics.workbench.service import CaseService
        from akiforensics.workbench.store import CaseStore
        self.case_id = uuid.uuid4()
        self.store = CaseStore(self.data)
        self.arts = ArtifactStore(self.data)
        self.svc = CaseService(self.store, self.arts)
        self._create_case()

    def tearDown(self):
        self._tmp.cleanup()

    def _create_case(self, **kw):
        snap = _analysis_snapshot(self.case_id, 0, **kw)
        self.store.create_case(self.case_id, snap, "investigation",
                               uuid.uuid4(), "p0" * 8)

    def test_stable_analysis_does_not_force_rx(self):
        stable_id = uuid.uuid4()
        self.store.create_case(
            stable_id,
            _analysis_snapshot(stable_id, 0, wall=False,
                               timing="timing_locked", scopes=0),
            "investigation", uuid.uuid4(), "pz" * 8)
        head = self.store.get(stable_id)
        self.assertIsNone(self.svc.offer_next(head))

    def test_user_can_request_one_rx_check(self):
        head = self.store.get(self.case_id)
        offer = self.svc.offer_next(head)
        self.assertIsNotNone(offer)
        self.assertEqual(offer.finding_id, "hf_boundary")
        after = self.svc.create_review(self.case_id, _ctx(head.revision),
                                       offer.finding_id)
        self.assertEqual(after.status, "reviewing")
        self.assertIsNotNone(after.active_task_id)
        task = next(t for t in after.tasks if t.task_id == after.active_task_id)
        self.assertEqual(task.state, "preparing")
        self.assertEqual(task.round, 1)

    def test_only_one_active_task(self):
        from akiforensics.workbench.service import WorkflowError
        head = self.store.get(self.case_id)
        self.svc.create_review(self.case_id, _ctx(head.revision), "hf_boundary")
        head = self.store.get(self.case_id)
        with self.assertRaises(WorkflowError):
            self.svc.create_review(self.case_id, _ctx(head.revision),
                                   "hf_boundary")

    def test_skip_and_resume_are_valid(self):
        head = self.store.get(self.case_id)
        snap = self.svc.create_review(self.case_id, _ctx(head.revision),
                                      "hf_boundary")
        tid = snap.active_task_id
        snap = self.svc.advance_task(tid, _ctx(snap.revision), "skip")
        task = next(t for t in snap.tasks if t.task_id == tid)
        self.assertEqual(task.state, "skipped")
        self.assertIsNone(snap.active_task_id)
        self.assertEqual(snap.status, "ready")
        snap = self.svc.advance_task(tid, _ctx(snap.revision), "resume")
        task = next(t for t in snap.tasks if t.task_id == tid)
        self.assertEqual(task.state, "awaiting_material")
        self.assertEqual(snap.active_task_id, tid)

    def test_three_tasks_require_explicit_continue(self):
        from akiforensics.workbench.service import WorkflowError
        for _ in range(3):
            head = self.store.get(self.case_id)
            snap = self.svc.create_review(self.case_id, _ctx(head.revision),
                                          "hf_boundary")
            self.svc.advance_task(snap.active_task_id, _ctx(snap.revision),
                                  "skip")
        head = self.store.get(self.case_id)
        with self.assertRaises(WorkflowError):
            self.svc.create_review(self.case_id, _ctx(head.revision),
                                   "hf_boundary")
        head = self.store.get(self.case_id)
        more = self.svc.create_review(self.case_id, _ctx(head.revision),
                                      "hf_boundary", allow_more=True)
        self.assertEqual(len(more.tasks), 4)

    def test_operator_projection_omits_engine_answers(self):
        head = self.store.get(self.case_id)
        snap = self.svc.create_review(self.case_id, _ctx(head.revision),
                                      "hf_boundary")
        view = self.svc.operator_view(snap.active_task_id)
        dumped = view.model_dump_json()
        for forbidden in ("20100", "AI_EVIDENCE", "lossy", "hypothesis",
                          "cutoff"):
            self.assertNotIn(forbidden, dumped)
        self.assertEqual(view.source_alias.startswith("source-"), True)
        self.assertTrue(view.instructions_zh)
        self.assertIn("image/png", view.intake_accepts)
        self.assertEqual(view.step, "preparing")


class ScopeComparisonTests(unittest.TestCase):
    def _scope(self, *, start=0, end=44100, channel="mono"):
        from akiforensics.workbench.models import MeasurementScope
        return MeasurementScope(source_asset_id=uuid.uuid4(),
                                start_sample=start, end_sample=end,
                                sample_rate=44100, channel_selector=channel,
                                algorithm="spectral_cutoff", version="0.4.0",
                                fft_size=8192, window="hann")

    def _scoped(self, value=20100.0, *, start=0, end=44100, channel="mono"):
        from akiforensics.workbench.models import ScopedMeasurement
        return ScopedMeasurement(feature="hf_boundary",
                                 scope=self._scope(start=start, end=end,
                                                   channel=channel),
                                 value=value, unit="Hz",
                                 method="spectral_cutoff", version="0.4.0")

    def _obs(self, value=20100.0, *, channel="mono"):
        from akiforensics.workbench.models import (ArtifactRegion,
                                                   ConfirmedObservation,
                                                   Observation)
        o = Observation(observation_id="o1", feature="hf_boundary",
                        outcome="value", value=value, unit="Hz",
                        reading_method="screen_display",
                        source_artifact_id=uuid.uuid4(),
                        region=ArtifactRegion(x=0.1, y=0.1, width=0.2,
                                              height=0.2),
                        channel=channel)
        return ConfirmedObservation(evidence_id=uuid.uuid4(), observation=o)

    def test_mono_lr_or_interval_mismatch_is_not_comparable(self):
        from akiforensics.workbench.workflow import compare_scope
        engine = self._scoped()
        lr = compare_scope(engine, self._obs(channel="left"),
                           human_scope=self._scope(channel="left"))
        self.assertEqual(lr.result, "not_comparable")
        interval = compare_scope(engine, self._obs(channel="mono"),
                                 human_scope=self._scope(start=1000))
        self.assertEqual(interval.result, "not_comparable")

    def test_matching_mono_scope_is_indicative_not_authoritative(self):
        from akiforensics.workbench.workflow import compare_scope
        ok = compare_scope(self._scoped(), self._obs(),
                           human_scope=self._scope())
        self.assertEqual(ok.result, "consistent")
        self.assertEqual(ok.strength, "indicative")
        near = compare_scope(self._scoped(), self._obs(value=20250),
                             human_scope=self._scope())
        self.assertEqual(near.result, "consistent")
        far = compare_scope(self._scoped(), self._obs(value=20700),
                            human_scope=self._scope())
        self.assertEqual(far.result, "conflicting")

    def test_unknown_observation_is_not_comparable(self):
        from akiforensics.workbench.models import (ArtifactRegion,
                                                   ConfirmedObservation,
                                                   Observation)
        from akiforensics.workbench.workflow import compare_scope
        o = Observation(observation_id="o1", feature="hf_boundary",
                        outcome="unreadable", reading_method="graph_estimate",
                        note="blurred")
        obs = ConfirmedObservation(evidence_id=uuid.uuid4(), observation=o)
        res = compare_scope(self._scoped(), obs,
                            human_scope=self._scope())
        self.assertEqual(res.result, "not_comparable")


class InstructionHonestyTests(unittest.TestCase):
    def test_multiresolution_guide_cannot_attribute_codec_vs_eq(self):
        from akiforensics.workbench.workflow import RX_INSTRUCTIONS
        text = " ".join(RX_INSTRUCTIONS)
        self.assertIn("不用于区分", text)
        self.assertIn("编码", text)
        self.assertIn("均衡", text)


if __name__ == "__main__":
    unittest.main()
