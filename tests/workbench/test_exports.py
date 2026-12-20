"""Export tests (Task 9): fixed revision, atomic failure, plots + evidence."""

from __future__ import annotations

import io
import json
import sys
import tempfile
import unittest
import uuid
from datetime import datetime, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "src"))

from akiforensics.workbench.models import (ArtifactRegion,
                                           ComparisonResult,  # noqa: E402
                                           ConfirmedObservation,
                                           EvidenceRecord, MeasurementScope,
                                           Observation, ScopedMeasurement)
from tests.workbench.test_review_submission import (  # noqa: E402
    _snapshot_with_analysis)


class ExportTests(unittest.TestCase):
    def setUp(self):
        from akiforensics.workbench.artifacts import ArtifactStore
        from akiforensics.workbench.exports import ExportService
        from akiforensics.workbench.store import CaseStore
        self._tmp = tempfile.TemporaryDirectory()
        self.data = Path(self._tmp.name)
        self.case_id = uuid.uuid4()
        self.store = CaseStore(self.data)
        self.arts = ArtifactStore(self.data)
        self.exports = ExportService(self.data, self.store, self.arts)
        self.store.create_case(self.case_id,
                               _snapshot_with_analysis(self.case_id),
                               "investigation", uuid.uuid4(), "p0" * 8)

    def tearDown(self):
        self._tmp.cleanup()

    def _commit(self, revision, **update):
        head = self.store.get(self.case_id)
        nxt = head.model_copy(update={"revision": revision,
                                      "updated_at": datetime.now(timezone.utc),
                                      **update})
        self.store.commit(self.case_id, head.revision, uuid.uuid4(),
                          f"p{revision}" * 8, nxt)
        return nxt

    def test_export_uses_requested_revision_even_if_head_advances(self):
        ref = self.exports.build(self.case_id, 0)
        self._commit(1, status="reviewing")
        self.assertEqual(ref.case_revision, 0)
        manifest = json.loads(self.exports.path(ref.export_id,
                                                "manifest.json")
                              .read_text(encoding="utf-8"))
        self.assertEqual(manifest["case_revision"], 0)
        case = json.loads(self.exports.path(ref.export_id, "case.json")
                         .read_text(encoding="utf-8"))
        self.assertEqual(case["revision"], 0)

    def test_export_failure_keeps_previous_manifest(self):
        ref = self.exports.build(self.case_id, 0)
        from akiforensics.workbench.exports import ExportError
        with self.assertRaises(ExportError):
            self.exports.build(self.case_id, 99)  # missing revision
        manifest = self.exports.path(ref.export_id, "manifest.json")
        self.assertTrue(manifest.is_file())

    def test_reopened_store_exports_existing_plots_and_human_evidence(self):
        from PIL import Image
        buf = io.BytesIO()
        Image.new("RGB", (40, 30), "black").save(buf, format="PNG")
        plot = self.arts.ingest(io.BytesIO(buf.getvalue()), self.case_id,
                                "plot", "figure.png", media_type="image/png")
        scope = MeasurementScope(source_asset_id=uuid.uuid4(),
                                 start_sample=0, end_sample=44100,
                                 sample_rate=44100, channel_selector="mono",
                                 algorithm="spectral_cutoff", version="0.4.0",
                                 fft_size=8192, window="hann")
        obs = Observation(observation_id="o1", feature="hf_boundary",
                          outcome="value", value=20100.0, unit="Hz",
                          reading_method="screen_display",
                          source_artifact_id=uuid.uuid4(),
                          region=ArtifactRegion(x=0.1, y=0.1, width=0.2,
                                                height=0.2), channel="mono")
        evidence = EvidenceRecord(
            evidence_id=uuid.uuid4(), case_id=self.case_id,
            task_id=uuid.uuid4(), draft_id=uuid.uuid4(),
            observations=[obs], created_at=datetime.now(timezone.utc))
        comp = ComparisonResult(comparison_id=uuid.uuid4(),
                                engine=ScopedMeasurement(
                                    feature="hf_boundary", scope=scope,
                                    value=20100.0, unit="Hz",
                                    method="spectral_cutoff", version="0.4.0"),
                                human=ConfirmedObservation(
                                    evidence_id=evidence.evidence_id,
                                    observation=obs),
                                result="consistent", strength="indicative",
                                reason="within tolerance", tolerance=200.0)
        analysis = self.store.get(self.case_id).analysis.model_copy(
            update={"plot_artifact_ids": [plot.id]})
        self._commit(1, analysis=analysis, evidence=[evidence],
                     comparisons=[comp])
        # reopen with fresh instances (new process would see the same files)
        from akiforensics.workbench.artifacts import ArtifactStore
        from akiforensics.workbench.exports import ExportService
        from akiforensics.workbench.store import CaseStore
        reopened = ExportService(self.data, CaseStore(self.data),
                                 ArtifactStore(self.data))
        ref = reopened.build(self.case_id, 1)
        html = reopened.path(ref.export_id, "report.html").read_text(
            encoding="utf-8")
        self.assertIn("data:image/png;base64", html)
        self.assertIn("hf_boundary", html)
        self.assertIn("consistent", html)
        self.assertIn("thresholds", html)
        self.assertNotIn("probability", html.lower())

    def test_manifest_hashes_match_files(self):
        import hashlib
        ref = self.exports.build(self.case_id, 0)
        manifest = json.loads(self.exports.path(ref.export_id, "manifest.json")
                              .read_text(encoding="utf-8"))
        for name, sha in manifest["files"].items():
            data = self.exports.path(ref.export_id, name).read_bytes()
            self.assertEqual(hashlib.sha256(data).hexdigest(), sha)


if __name__ == "__main__":
    unittest.main()
