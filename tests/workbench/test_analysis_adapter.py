"""Analysis adapter tests (Task 3): compact persisted bundle, scopes, limits."""

from __future__ import annotations

import sys
import tempfile
import unittest
import uuid
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "src"))
sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "tests"))


def _walled_source(data_dir: Path):
    """Create a brick-walled stereo FLAC and register it as a managed source."""
    import fixtures as fx
    from akiforensics.workbench.artifacts import ArtifactStore
    from akiforensics.workbench.models import AnalysisSettings, SourceAsset

    work = Path(tempfile.mkdtemp(dir=data_dir))
    noise = fx.render_band_noise(work / "noise.wav", cutoff_hz=20500)
    flac = fx.wav_to_flac(noise, work / "item.flac")
    arts = ArtifactStore(data_dir)
    case_id = uuid.uuid4()
    with open(flac, "rb") as fh:
        ref = arts.ingest(fh, case_id, "audio_source", "item.flac",
                          media_type="audio/flac")
    from akiforensics.workbench import analysis as _  # noqa: F401  (import check)
    from akiforensics import decode
    info = decode.probe(str(flac))
    audio = next(s for s in info["streams"] if s["codec_type"] == "audio")
    source = SourceAsset(
        id=uuid.uuid4(), sha256=ref.sha256, bytes=ref.bytes,
        display_name="item.flac", artifact_id=ref.id,
        format="flac", sample_rate=int(audio["sample_rate"]),
        channels=int(audio["channels"]),
        channel_layout=audio.get("channel_layout") or "stereo",
        duration_s=float(info["format"]["duration"]))
    settings = AnalysisSettings(thresholds_version="v0-n1.1",
                                software_version="0.4.0",
                                limits={"max_seconds": 600, "max_channels": 2})
    return arts, source, settings


class AdapterTests(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.data = Path(self._tmp.name)

    def tearDown(self):
        self._tmp.cleanup()

    def test_compact_bundle_has_persisted_plots_and_scopes(self):
        from akiforensics.workbench.analysis import AnalysisAdapter
        arts, source, settings = _walled_source(self.data)
        adapter = AnalysisAdapter(arts)
        stages = []
        bundle = adapter.run(source, settings, stages.append)
        self.assertEqual(bundle.run.source_sha256, source.sha256)
        self.assertIn("plots", stages)
        self.assertTrue(bundle.artifacts)
        for ref in bundle.artifacts:
            self.assertTrue(arts.resolve(ref.id).is_file())
        self.assertTrue(bundle.run.candidate_scopes,
                        "brick-wall source should offer an RX scope")
        self.assertIn("legs", bundle.run.legacy_assessment)
        dumped = bundle.run.model_dump_json()
        for forbidden in ("_plotdata", "_stereo", "spec_db"):
            self.assertNotIn(forbidden, dumped)

    def test_stage_labels_are_real(self):
        from akiforensics.workbench.analysis import AnalysisAdapter, STAGES
        arts, source, settings = _walled_source(self.data)
        seen = []
        AnalysisAdapter(arts).run(source, settings, seen.append)
        self.assertTrue(set(seen) <= set(STAGES))
        self.assertEqual(seen[0], "probe")

    def test_rejects_unsupported_limits(self):
        from akiforensics.workbench.analysis import (AnalysisAdapter,
                                                     AnalysisError)
        arts, source, settings = _walled_source(self.data)
        strict = settings.model_copy(update={"limits": {"max_seconds": 1.0,
                                                        "max_channels": 2}})
        with self.assertRaises(AnalysisError):
            AnalysisAdapter(arts).run(source, strict, lambda _s: None)
        too_many = settings.model_copy(update={"limits": {"max_seconds": 600,
                                                          "max_channels": 1}})
        with self.assertRaises(AnalysisError):
            AnalysisAdapter(arts).run(source, too_many, lambda _s: None)


if __name__ == "__main__":
    unittest.main()
