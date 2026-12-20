"""Adapter from the legacy DSP engine to persisted workbench results.

The adapter reuses the existing measurement code unchanged, generates plots
while runtime arrays are still available, records candidate review scopes as
typed intervals, and returns only compact JSON-safe state.
"""

from __future__ import annotations

import shutil
import tempfile
import uuid
from dataclasses import dataclass
from pathlib import Path
from typing import Callable

from .. import __version__ as software_version
from .. import beatgrid, decode, metadata, spectral, tasks, verdict
from .. import config as legacy_config
from .. import report as legacy_report
from .artifacts import ArtifactStore, ArtifactValidationError
from .models import (AnalysisRun, AnalysisSettings, ArtifactRef,
                     MeasurementScope, SourceAsset)

STAGES = ("probe", "decode", "measure", "plots", "scopes", "serialize")


class AnalysisError(RuntimeError):
    pass


@dataclass
class AnalysisBundle:
    run: AnalysisRun
    artifacts: list[ArtifactRef]


class AnalysisAdapter:
    def __init__(self, artifacts: ArtifactStore, cfg: dict | None = None):
        self.artifacts = artifacts
        self.cfg = cfg

    def run(self, source: SourceAsset, settings: AnalysisSettings,
            progress: Callable[[str], None],
            job_id: uuid.UUID | None = None) -> AnalysisBundle:
        progress("probe")
        path = self.artifacts.resolve(source.artifact_id)
        limits = {"max_seconds": 600.0, "max_channels": 2,
                  "max_bytes": 512 * 1024 * 1024, **(settings.limits or {})}
        info = decode.probe(str(path))
        audio = next((s for s in info["streams"]
                      if s.get("codec_type") == "audio"), None)
        if audio is None:
            raise AnalysisError("no audio stream")
        channels = int(audio.get("channels") or 0)
        duration = float(info.get("format", {}).get("duration") or 0)
        if channels > int(limits["max_channels"]):
            raise AnalysisError(
                f"{channels} channels exceeds the workbench limit "
                f"({limits['max_channels']}); use the legacy CLI")
        if duration > float(limits["max_seconds"]):
            raise AnalysisError(
                f"duration {duration:.0f}s exceeds the workbench limit "
                f"({limits['max_seconds']:.0f}s)")
        if source.bytes > int(limits["max_bytes"]):
            raise AnalysisError("source exceeds the workbench byte limit")

        cfg = self.cfg or legacy_config.load()
        progress("decode")
        sr = int(audio["sample_rate"])
        _, stereo, mono = decode.decode_work(str(path), sample_rate=sr,
                                             channels=channels)
        progress("measure")
        meta = metadata.analyze(str(path), info)
        spec = spectral.analyze(mono, sr, cfg["spectral"])
        beats = beatgrid.analyze(mono, sr, cfg["beatgrid"])
        verd = verdict.aggregate(meta, spec, beats, meta.get("container", ""), cfg)
        result = {
            "file": {"path": str(path), "name": source.display_name,
                     "size_bytes": source.bytes, "duration_s": duration,
                     "sha256": source.sha256},
            "metadata": meta, "spectral": spec, "beatgrid": beats,
            "verdict": verd,
            "channels_meta": {"channel_count": channels,
                              "layout": audio.get("channel_layout") or "unknown",
                              "multichannel_support": "stable" if channels <= 2 else "experimental"},
            "analysis_revision": 1, "evidence_revision": 0,
        }

        progress("plots")
        workdir = Path(tempfile.mkdtemp(prefix="akif_workbench_plots_"))
        plot_refs: list[ArtifactRef] = []
        try:
            plot_paths = legacy_report.render_plots(result, workdir)
            source_ref = self.artifacts.ref(source.artifact_id)
            for _name, png in sorted(plot_paths.items()):
                with open(png, "rb") as fh:
                    plot_refs.append(self.artifacts.ingest(
                        fh, source_ref.case_id, "plot", Path(png).name,
                        media_type="image/png"))
        except ArtifactValidationError as exc:  # pragma: no cover - defensive
            raise AnalysisError(f"plot persistence failed: {exc}") from exc
        finally:
            shutil.rmtree(workdir, ignore_errors=True)

        progress("scopes")
        candidate_scopes: list[MeasurementScope] = []
        wall = spec.get("brick_wall")
        if wall and duration > 1.0:
            start_s, end_s = tasks._band_center_segment(result, 16000, 19500,
                                                        10.0, duration)
            candidate_scopes.append(MeasurementScope(
                source_asset_id=source.id,
                start_sample=int(start_s * sr),
                end_sample=int(min(end_s, duration) * sr),
                sample_rate=sr, channel_selector="mono",
                algorithm="spectral_cutoff", version=software_version,
                fft_size=8192, window="hann"))

        progress("serialize")
        compact = legacy_report._jsonable(result)
        compact.pop("manual_tasks", None)
        run = AnalysisRun(
            run_id=uuid.uuid4(), job_id=job_id or uuid.uuid4(),
            source_id=source.id, source_sha256=source.sha256,
            config_sha256=settings.canonical_sha256(),
            versions={"thresholds": settings.thresholds_version,
                      "software": software_version,
                      "evidence_model": "3"},
            metrics=compact,
            legacy_assessment=verd,
            plot_artifact_ids=[r.id for r in plot_refs],
            candidate_scopes=candidate_scopes)
        return AnalysisBundle(run=run, artifacts=plot_refs)
