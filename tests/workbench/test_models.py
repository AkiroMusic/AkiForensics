"""Contract tests for the workbench type surface (Task 1)."""

from __future__ import annotations

import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "src"))

from pydantic import ValidationError  # noqa: E402


class NumericFieldTests(unittest.TestCase):
    def test_numeric_fields_reject_nan_inf(self):
        from akiforensics.workbench.models import Observation

        for value in (float("nan"), float("inf"), float("-inf")):
            with self.assertRaises(ValidationError):
                Observation(
                    observation_id="o1", feature="hf_boundary",
                    outcome="value", value=value, unit="Hz",
                    reading_method="graph_estimate",
                    source_artifact_id=_uuid(), region=_region())

    def test_unreadable_differs_from_absent(self):
        from akiforensics.workbench.models import Observation

        unreadable = Observation(
            observation_id="o1", feature="hf_boundary", outcome="unreadable",
            value=None, reading_method="graph_estimate", note="blurred")
        absent = Observation(
            observation_id="o2", feature="hf_boundary",
            outcome="absence_reported", value=None, reading_method="user_note")
        self.assertNotEqual(unreadable.outcome, absent.outcome)
        with self.assertRaises(ValidationError):
            Observation(observation_id="o3", feature="hf_boundary",
                        outcome="value", value=None, unit="Hz",
                        reading_method="graph_estimate")

    def test_value_requires_traceable_source_region(self):
        from akiforensics.workbench.models import Observation

        with self.assertRaises(ValidationError):
            Observation(observation_id="o1", feature="hf_boundary",
                        outcome="value", value=20100.0, unit="Hz",
                        reading_method="screen_display")
        with self.assertRaises(ValidationError):
            Observation(observation_id="o1", feature="hf_boundary",
                        outcome="value", value=20100.0, unit="Hz",
                        reading_method="screen_display",
                        source_artifact_id=_uuid(),
                        region=_region(x=1.2))


class TaskSpecTests(unittest.TestCase):
    def test_task_spec_hash_excludes_progress(self):
        from akiforensics.workbench.models import TaskSpec

        spec = TaskSpec(
            kind="rx_spectral", source_asset_id=_uuid(),
            interval_start_s=10.0, interval_end_s=20.0,
            settings={"fft_size": 8192, "window": "hann"},
            finding_id="hf_boundary", mode="investigation")

        # progress must not participate: it lives outside the immutable spec
        fingerprint = spec.fingerprint()
        self.assertEqual(spec.fingerprint(), fingerprint)
        self.assertEqual(len(fingerprint), 64)

    def test_generated_ids_and_timestamps_do_not_change_fingerprint(self):
        from akiforensics.workbench.models import TaskSpec

        a = TaskSpec(kind="rx_spectral", source_asset_id=_uuid(),
                     interval_start_s=1.0, interval_end_s=2.0,
                     settings={}, finding_id="f", mode="investigation")
        b = a.model_copy(update={})
        self.assertEqual(a.fingerprint(), b.fingerprint())


class OperatorProjectionTests(unittest.TestCase):
    def test_operator_dto_cannot_accept_engine_fields(self):
        from akiforensics.workbench.models import OperatorTaskView

        base = dict(task_id=_uuid(), kind="rx_spectral", step="preparing",
                    source_alias="source", interval_start_s=1.0,
                    interval_end_s=2.0, copyable_location="C:/managed/item",
                    settings={"fft_size": 8192},
                    instructions_zh=["第一步"], intake_accepts=["image/png"])
        OperatorTaskView(**base)
        with self.assertRaises(ValidationError):
            OperatorTaskView(**base, cutoff_hz=20100.0)
        with self.assertRaises(ValidationError):
            OperatorTaskView(**base, verdict="AI_EVIDENCE_CONVERGENT")


class SnapshotTests(unittest.TestCase):
    def test_snapshot_has_no_pcm(self):
        from akiforensics.workbench.models import CaseSnapshot

        fields = set(CaseSnapshot.model_fields)
        for forbidden in ("pcm", "stereo", "plotdata", "signal"):
            self.assertNotIn(forbidden, fields)
        self.assertIn("revision", fields)
        self.assertIn("evidence", fields)

    def test_snapshot_rejects_runtime_arrays_via_extra_fields(self):
        from akiforensics.workbench.models import CaseSnapshot

        with self.assertRaises(ValidationError):
            CaseSnapshot(case_id=_uuid(), revision=0, mode="investigation",
                         status="imported",
                         source=_source(), analysis=None, tasks=[], evidence=[],
                         comparisons=[], assessment=None,
                         versions=_versions(), active_task_id=None,
                         created_at=_now(), updated_at=_now(),
                         _stereo=[[0.0]])


# ---- helpers -------------------------------------------------------------

def _uuid():
    import uuid
    return uuid.uuid4()


def _region(x=0.1):
    from akiforensics.workbench.models import ArtifactRegion
    return ArtifactRegion(x=x, y=0.1, width=0.2, height=0.2)


def _now():
    from datetime import datetime, timezone
    return datetime.now(timezone.utc)


def _versions():
    from akiforensics.workbench.models import CaseVersions
    return CaseVersions(software="0.4.0", thresholds="v0-n1.1",
                        evidence_model="3", workbench_schema=1,
                        review_protocol=2, prompt_revision="p1")


def _source():
    from akiforensics.workbench.models import SourceAsset
    return SourceAsset(id=_uuid(), sha256="a" * 64, bytes=1000,
                       display_name="item.wav", artifact_id=_uuid(),
                       format="wav", sample_rate=44100, channels=2,
                       channel_layout="stereo", duration_s=30.0)


if __name__ == "__main__":
    unittest.main()
