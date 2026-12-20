"""Job supervisor: persisted states, one DSP job at a time, honest recovery."""

from __future__ import annotations

import json
import os
import subprocess
import sys
import threading
import uuid
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from pathlib import Path
from typing import Callable

from .artifacts import ArtifactStore
from .models import (AnalysisRun, ArtifactRef, CaseSnapshot, JobRecord,
                     JobRef, JobState)
from .processes import OwnedProcess
from .store import CaseStore, connect

Executor = Callable[[uuid.UUID, dict, Callable[[str], None]], dict]


def _now() -> datetime:
    return datetime.now(timezone.utc)


class JobError(RuntimeError):
    pass


class JobRunner:
    def __init__(self, data_dir: Path, store: CaseStore,
                 artifacts: ArtifactStore, *, executor: Executor | None = None,
                 auto_thread: bool = True, poll_interval: float = 0.2):
        self.data_dir = Path(data_dir)
        self.store = store
        self.artifacts = artifacts
        self.executor = executor or self._subprocess_executor
        self.auto_thread = auto_thread
        self.poll_interval = poll_interval
        self._pool: ThreadPoolExecutor | None = None
        self._active: dict[uuid.UUID, OwnedProcess] = {}
        self._lock = threading.Lock()

    # -- queue ------------------------------------------------------------
    def enqueue(self, kind: str, case_id: uuid.UUID,
                task_id: uuid.UUID | None, request_id: uuid.UUID,
                payload: dict) -> JobRef:
        conn = connect(self.data_dir)
        try:
            with conn:
                row = conn.execute(
                    "SELECT job_id, state FROM jobs WHERE case_id=? AND"
                    " request_id=?", (str(case_id), str(request_id))).fetchone()
                if row is not None:
                    return JobRef(job_id=uuid.UUID(row["job_id"]),
                                  state=row["state"])
                job_id = uuid.uuid4()
                conn.execute(
                    "INSERT INTO jobs(job_id, kind, case_id, task_id, state,"
                    " stage, error, result_revision, request_id, payload_json,"
                    " updated_at) VALUES (?,?,?,?,?,?,?,?,?,?,?)",
                    (str(job_id), kind, str(case_id),
                     str(task_id) if task_id else None, "queued", None, None,
                     None, str(request_id),
                     json.dumps(payload, ensure_ascii=False, sort_keys=True,
                                default=str),
                     _now().isoformat()))
        finally:
            conn.close()
        if self.auto_thread:
            self._submit(job_id)
        return JobRef(job_id=job_id, state="queued")

    def get(self, job_id: uuid.UUID) -> JobRecord:
        conn = connect(self.data_dir)
        try:
            row = conn.execute("SELECT * FROM jobs WHERE job_id=?",
                               (str(job_id),)).fetchone()
        finally:
            conn.close()
        if row is None:
            raise JobError(f"unknown job {job_id}")
        return JobRecord(
            job_id=uuid.UUID(row["job_id"]), kind=row["kind"],
            case_id=uuid.UUID(row["case_id"]),
            task_id=uuid.UUID(row["task_id"]) if row["task_id"] else None,
            state=row["state"], stage=row["stage"], error=row["error"],
            result_revision=row["result_revision"])

    def cancel(self, job_id: uuid.UUID, request_id: uuid.UUID) -> JobRecord:
        state = self.get(job_id).state
        if state in ("queued", "running"):
            with self._lock:
                proc = self._active.get(job_id)
            if proc is not None:
                proc.terminate_tree()
            self._set_state(job_id, "cancelled")
        return self.get(job_id)

    def recover_interrupted(self) -> int:
        conn = connect(self.data_dir)
        try:
            with conn:
                cur = conn.execute(
                    "UPDATE jobs SET state='interrupted' WHERE state IN"
                    " ('queued','running')")
                return cur.rowcount
        finally:
            conn.close()

    # -- execution --------------------------------------------------------
    def run_job(self, job_id: uuid.UUID) -> JobRecord:
        job = self.get(job_id)
        if job.state != "queued":
            return job
        self._set_state(job_id, "running")
        payload = self._payload(job_id)
        stage_cb = lambda s: self._set_stage(job_id, s)  # noqa: E731
        try:
            result = self.executor(job_id, payload, stage_cb)
        except Exception as exc:  # worker failures stay visible
            self._set_state(job_id, "failed", error=str(exc)[:800])
            return self.get(job_id)
        if self.get(job_id).state == "cancelled":
            return self.get(job_id)
        self._apply(job_id, job, result)
        return self.get(job_id)

    def _apply(self, job_id: uuid.UUID, job: JobRecord, result: dict) -> None:
        head = self.store.get(job.case_id)
        run = AnalysisRun.model_validate(result["run"])
        if head.analysis is not None and head.analysis.job_id != job_id:
            self._set_state(job_id, "failed",
                            error="superseded by a newer analysis result")
            return
        next_snapshot = head.model_copy(update={
            "revision": head.revision + 1,
            "analysis": run,
            "status": "ready",
            "updated_at": _now(),
        })
        self.store.commit(job.case_id, head.revision,
                          _result_request_id(job_id),
                          f"job-result:{job_id}", next_snapshot)
        self._set_state(job_id, "succeeded",
                        result_revision=next_snapshot.revision)

    def _subprocess_executor(self, job_id: uuid.UUID, payload: dict,
                             stage: Callable[[str], None]) -> dict:
        job_dir = self.data_dir / "jobs" / str(job_id)
        job_dir.mkdir(parents=True, exist_ok=True)
        payload_path = job_dir / "payload.json"
        result_path = job_dir / "result.json"
        stage_path = job_dir / "stage"
        payload_path.write_text(json.dumps(payload, ensure_ascii=False),
                                encoding="utf-8")
        result_path.unlink(missing_ok=True)
        stage_path.write_text("queued", encoding="utf-8")
        import akiforensics
        package_root = str(Path(akiforensics.__file__).resolve().parents[1])
        env = dict(os.environ)
        env["PYTHONPATH"] = package_root + os.pathsep + env.get("PYTHONPATH", "")
        proc = OwnedProcess([
            sys.executable, "-m", "akiforensics.workbench.worker",
            "--job-id", str(job_id), "--data-dir", str(self.data_dir),
            "--payload", str(payload_path), "--result", str(result_path),
            "--stage", str(stage_path)], env=env)
        with self._lock:
            self._active[job_id] = proc
        try:
            proc.start()
            while proc.poll() is None:
                try:
                    stage(stage_path.read_text(encoding="utf-8").strip()
                          or "running")
                except OSError:
                    pass
                if self.get(job_id).state == "cancelled":
                    proc.terminate_tree()
                    break
                threading.Event().wait(self.poll_interval)
            code = proc.poll()
            if self.get(job_id).state == "cancelled":
                raise JobError("cancelled")
            if code != 0 or not result_path.is_file():
                raise JobError(f"worker exited with status {code}")
            return json.loads(result_path.read_text(encoding="utf-8"))
        finally:
            with self._lock:
                self._active.pop(job_id, None)

    # -- helpers ----------------------------------------------------------
    def _submit(self, job_id: uuid.UUID) -> None:
        if self._pool is None:
            self._pool = ThreadPoolExecutor(max_workers=1,
                                            thread_name_prefix="akif-job")
        self._pool.submit(self.run_job, job_id)

    def stop(self) -> None:
        if self._pool is not None:
            self._pool.shutdown(wait=False, cancel_futures=True)
            self._pool = None
        with self._lock:
            procs = list(self._active.values())
        for proc in procs:
            proc.terminate_tree()

    def _payload(self, job_id: uuid.UUID) -> dict:
        conn = connect(self.data_dir)
        try:
            row = conn.execute("SELECT payload_json FROM jobs WHERE job_id=?",
                               (str(job_id),)).fetchone()
        finally:
            conn.close()
        return json.loads(row["payload_json"])

    def _set_state(self, job_id: uuid.UUID, state: JobState,
                   error: str | None = None,
                   result_revision: int | None = None) -> None:
        conn = connect(self.data_dir)
        try:
            with conn:
                if error is not None:
                    conn.execute(
                        "UPDATE jobs SET state=?, error=?, updated_at=? WHERE"
                        " job_id=?", (state, error, _now().isoformat(),
                                      str(job_id)))
                elif result_revision is not None:
                    conn.execute(
                        "UPDATE jobs SET state=?, result_revision=?,"
                        " updated_at=? WHERE job_id=?",
                        (state, result_revision, _now().isoformat(),
                         str(job_id)))
                else:
                    conn.execute(
                        "UPDATE jobs SET state=?, updated_at=? WHERE job_id=?",
                        (state, _now().isoformat(), str(job_id)))
        finally:
            conn.close()

    def _set_stage(self, job_id: uuid.UUID, stage: str) -> None:
        conn = connect(self.data_dir)
        try:
            with conn:
                conn.execute(
                    "UPDATE jobs SET stage=?, updated_at=? WHERE job_id=?",
                    (stage, _now().isoformat(), str(job_id)))
        finally:
            conn.close()

    # test helper: simulate a crash that left the job running
    def mark_running_for_test(self, job_id: uuid.UUID) -> None:
        self._set_state(job_id, "running", error=None)


def _result_request_id(job_id: uuid.UUID) -> uuid.UUID:
    return uuid.uuid5(uuid.NAMESPACE_URL, f"akiforensics:job-result:{job_id}")
