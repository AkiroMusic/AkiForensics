"""DSP worker process entry.

Invoked by the job supervisor with a JSON payload; writes stage updates and
the compact result. The worker holds no database connection and never
publishes anything itself — the supervisor commits revisions after a
successful exit.
"""

from __future__ import annotations

import argparse
import json
import sys
import uuid
from pathlib import Path

from .artifacts import ArtifactStore
from .analysis import AnalysisAdapter
from .models import AnalysisSettings, SourceAsset


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="akiforensics.workbench.worker")
    ap.add_argument("--job-id", required=True)
    ap.add_argument("--data-dir", required=True)
    ap.add_argument("--payload", required=True)
    ap.add_argument("--result", required=True)
    ap.add_argument("--stage", required=True)
    args = ap.parse_args(argv)

    data_dir = Path(args.data_dir)
    payload = json.loads(Path(args.payload).read_text(encoding="utf-8"))
    if payload.get("kind") != "analysis":
        _write_stage(args.stage, "failed")
        return 2

    stage_path = Path(args.stage)

    def progress(stage: str) -> None:
        _write_stage(stage_path, stage)

    source = SourceAsset.model_validate(payload["source"])
    settings = AnalysisSettings.model_validate(payload["settings"])
    adapter = AnalysisAdapter(ArtifactStore(data_dir))
    bundle = adapter.run(source, settings, progress, job_id=uuid.UUID(args.job_id))
    Path(args.result).write_text(json.dumps({
        "run": bundle.run.model_dump(mode="json"),
        "artifacts": [a.model_dump(mode="json") for a in bundle.artifacts],
    }, ensure_ascii=False), encoding="utf-8")
    progress("done")
    return 0


def _write_stage(path: Path, stage: str) -> None:
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(stage, encoding="utf-8")
    tmp.replace(path)


if __name__ == "__main__":
    sys.exit(main())
