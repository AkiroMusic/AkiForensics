"""Job supervisor tests (Task 3): persistence, retries, cancellation, staleness."""

from __future__ import annotations

import sys
import tempfile
import unittest
import uuid
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "src"))

from akiforensics.workbench.models import CaseSnapshot  # noqa: E402
from tests.workbench.test_store import make_snapshot  # noqa: E402


class FakeExecutor:
    """Deterministic stand-in for the DSP worker subprocess."""

    def __init__(self, fail=False):
        self.calls = []
        self.fail = fail

    def __call__(self, job_id, payload, stage):
        self.calls.append(job_id)
        stage("probe")
        stage("measure")
        if self.fail:
            raise RuntimeError("simulated worker crash")
        from akiforensics.workbench.models import (AnalysisRun, ArtifactRef,
                                                   MeasurementScope)
        run = AnalysisRun(
            run_id=uuid.uuid4(), job_id=job_id,
            source_id=payload["source_id"],
            source_sha256="a" * 64, config_sha256="c" * 64,
            versions={"thresholds": "v0-n1.1"},
            metrics={"note": "compact"},
            legacy_assessment={"verdict": "INCONCLUSIVE"},
            plot_artifact_ids=[], candidate_scopes=[])
        return {"run": run.model_dump(mode="json"), "artifacts": []}


class JobTests(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.data = Path(self._tmp.name)
        from akiforensics.workbench.artifacts import ArtifactStore
        from akiforensics.workbench.jobs import JobRunner
        from akiforensics.workbench.store import CaseStore
        self.case_id = uuid.uuid4()
        self.store = CaseStore(self.data)
        self.store.create_case(self.case_id, make_snapshot(self.case_id, 0),
                               "investigation", uuid.uuid4(), "p0" * 8)
        self.arts = ArtifactStore(self.data)
        self.executor = FakeExecutor()
        self.runner = JobRunner(self.data, self.store, self.arts,
                                executor=self.executor, auto_thread=False)

    def tearDown(self):
        self.runner.stop()
        self._tmp.cleanup()

    def _enqueue(self):
        return self.runner.enqueue("analysis", self.case_id, None,
                                   uuid.uuid4(),
                                   {"kind": "analysis",
                                    "source_id": self.store.get(self.case_id).source.id,
                                    "settings_sha256": "s" * 64})

    def test_job_success_commits_one_revision(self):
        ref = self._enqueue()
        self.assertEqual(ref.state, "queued")
        self.runner.run_job(ref.job_id)
        job = self.runner.get(ref.job_id)
        self.assertEqual(job.state, "succeeded")
        head = self.store.get(self.case_id)
        self.assertEqual(head.revision, 1)
        self.assertIsNotNone(head.analysis)
        self.assertEqual(head.status, "ready")
        self.assertEqual(job.result_revision, 1)

    def test_duplicate_enqueue_returns_same_job(self):
        rid = uuid.uuid4()
        a = self.runner.enqueue("analysis", self.case_id, None, rid,
                                {"kind": "analysis",
                                 "source_id": self.store.get(self.case_id).source.id,
                                 "settings_sha256": "s" * 64})
        b = self.runner.enqueue("analysis", self.case_id, None, rid,
                                {"kind": "analysis",
                                 "source_id": self.store.get(self.case_id).source.id,
                                 "settings_sha256": "s" * 64})
        self.assertEqual(a.job_id, b.job_id)

    def test_failed_worker_keeps_case_intact(self):
        self.executor.fail = True
        ref = self._enqueue()
        self.runner.run_job(ref.job_id)
        job = self.runner.get(ref.job_id)
        self.assertEqual(job.state, "failed")
        self.assertIn("simulated", job.error or "")
        self.assertEqual(self.store.get(self.case_id).revision, 0)

    def test_outdated_job_cannot_overwrite_new_analysis(self):
        first = self._enqueue()
        self.runner.run_job(first.job_id)
        analysis_before = self.store.get(self.case_id).analysis
        # simulate a newer analysis head, then finish the old job again
        head = self.store.get(self.case_id)
        newer = head.model_copy(update={
            "revision": head.revision + 1,
            "analysis": head.analysis.model_copy(update={"job_id": uuid.uuid4()}),
            "updated_at": head.updated_at})
        self.store.commit(self.case_id, head.revision, uuid.uuid4(),
                          "pnew" * 8, newer)
        self.runner.run_job(first.job_id)  # idempotent-ish re-run attempt
        job = self.runner.get(first.job_id)
        self.assertEqual(job.state, "succeeded")  # already done; no rewrite
        self.assertEqual(self.store.get(self.case_id).analysis.job_id,
                         newer.analysis.job_id)

    def test_running_job_recovers_as_interrupted(self):
        ref = self._enqueue()
        self.runner.mark_running_for_test(ref.job_id)
        reopened = type(self.runner)(self.data, self.store, self.arts,
                                     executor=self.executor,
                                     auto_thread=False)
        self.assertEqual(reopened.recover_interrupted(), 1)
        self.assertEqual(reopened.get(ref.job_id).state, "interrupted")
        reopened.stop()

    def test_cancel_queued_job(self):
        ref = self._enqueue()
        self.runner.cancel(ref.job_id, uuid.uuid4())
        self.assertEqual(self.runner.get(ref.job_id).state, "cancelled")
        self.runner.run_job(ref.job_id)
        self.assertEqual(self.store.get(self.case_id).revision, 0)
        self.assertEqual(self.executor.calls, [])


if __name__ == "__main__":
    unittest.main()
