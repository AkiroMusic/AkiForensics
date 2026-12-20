"""Durable store tests (Task 2): history, idempotency, conflicts, faults."""

from __future__ import annotations

import io
import sys
import tempfile
import unittest
import uuid
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "src"))

from akiforensics.workbench.models import CaseSnapshot  # noqa: E402


def make_snapshot(case_id, revision, *, status="imported"):
    from akiforensics.workbench.models import (CaseVersions, SourceAsset)
    import datetime as dt

    now = dt.datetime.now(dt.timezone.utc)
    return CaseSnapshot(
        case_id=case_id, revision=revision, mode="investigation",
        status=status,
        source=SourceAsset(id=uuid.uuid4(), sha256="a" * 64, bytes=100,
                           display_name="item.wav", artifact_id=uuid.uuid4(),
                           format="wav", sample_rate=44100, channels=2,
                           channel_layout="stereo", duration_s=10.0),
        versions=CaseVersions(software="0.4.0", thresholds="v0-n1.1",
                              evidence_model="3", workbench_schema=1,
                              review_protocol=2, prompt_revision="p1"),
        created_at=now, updated_at=now)


class StoreTestCase(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.data = Path(self._tmp.name)

    def tearDown(self):
        self._tmp.cleanup()

    def store(self):
        from akiforensics.workbench.store import CaseStore
        return CaseStore(self.data)


class HistoryTests(StoreTestCase):
    def test_reopen_preserves_head_and_history(self):
        s = self.store()
        case_id = uuid.uuid4()
        s.create_case(case_id, make_snapshot(case_id, 0), "investigation",
                      uuid.uuid4(), "p0" * 8)
        s.commit(case_id, 0, uuid.uuid4(), "p1" * 8,
                 make_snapshot(case_id, 1, status="ready"))

        reopened = self.store()
        head = reopened.get(case_id)
        self.assertEqual(head.revision, 1)
        self.assertEqual(head.status, "ready")
        old = reopened.get(case_id, 0)
        self.assertEqual(old.revision, 0)
        self.assertEqual(old.status, "imported")
        summaries = reopened.list_cases()
        self.assertEqual(summaries[0].head_revision, 1)
        self.assertEqual(summaries[0].display_name, "item.wav")

    def test_repeat_request_returns_original_result(self):
        s = self.store()
        case_id = uuid.uuid4()
        s.create_case(case_id, make_snapshot(case_id, 0), "investigation",
                      uuid.uuid4(), "p0" * 8)
        rid = uuid.uuid4()
        first = s.commit(case_id, 0, rid, "p1" * 8,
                         make_snapshot(case_id, 1, status="ready"))
        again = s.commit(case_id, 0, rid, "p1" * 8,
                         make_snapshot(case_id, 1, status="ready"))
        self.assertEqual(first.revision, again.revision)
        self.assertEqual(s.get(case_id).revision, 1)
        # a second distinct commit with a fresh request still works
        third = s.commit(case_id, 1, uuid.uuid4(), "p2" * 8,
                         make_snapshot(case_id, 2))
        self.assertEqual(third.revision, 2)

    def test_same_request_different_payload_conflicts(self):
        from akiforensics.workbench.store import RequestPayloadMismatch
        s = self.store()
        case_id = uuid.uuid4()
        s.create_case(case_id, make_snapshot(case_id, 0), "investigation",
                      uuid.uuid4(), "p0" * 8)
        rid = uuid.uuid4()
        s.commit(case_id, 0, rid, "p1" * 8, make_snapshot(case_id, 1))
        with self.assertRaises(RequestPayloadMismatch):
            s.commit(case_id, 0, rid, "zz" * 8, make_snapshot(case_id, 1))

    def test_stale_revision_is_domain_error(self):
        from akiforensics.workbench.store import StaleRevision
        s = self.store()
        case_id = uuid.uuid4()
        s.create_case(case_id, make_snapshot(case_id, 0), "investigation",
                      uuid.uuid4(), "p0" * 8)
        s.commit(case_id, 0, uuid.uuid4(), "p1" * 8, make_snapshot(case_id, 1))
        with self.assertRaises(StaleRevision) as ctx:
            s.commit(case_id, 0, uuid.uuid4(), "p2" * 8, make_snapshot(case_id, 1))
        self.assertIn("1", str(ctx.exception))  # current head reported

    def test_revision_gap_is_rejected(self):
        s = self.store()
        case_id = uuid.uuid4()
        s.create_case(case_id, make_snapshot(case_id, 0), "investigation",
                      uuid.uuid4(), "p0" * 8)
        with self.assertRaises(ValueError):
            s.commit(case_id, 0, uuid.uuid4(), "p9" * 8, make_snapshot(case_id, 5))


class ArtifactTests(StoreTestCase):
    def test_original_file_hash_unchanged(self):
        from akiforensics.workbench.artifacts import ArtifactStore
        src = self.data / "source.bin"
        payload = b'{"originals": "never modified"}'
        src.write_bytes(payload)
        before = src.read_bytes()
        arts = ArtifactStore(self.data)
        ref = arts.ingest(io.BytesIO(payload), uuid.uuid4(), "measurement_json",
                          "reading.bin")
        self.assertEqual(src.read_bytes(), before)
        self.assertEqual(ref.bytes, len(payload))

    def test_filename_traversal_never_controls_destination(self):
        from akiforensics.workbench.artifacts import ArtifactStore
        arts = ArtifactStore(self.data)
        case_id = uuid.uuid4()
        ref = arts.ingest(io.BytesIO(b'{"x": 1}'), case_id,
                          "measurement_json", "../../evil.bin")
        path = arts.resolve(ref.id)
        self.assertTrue(str(path.resolve()).startswith(
            str((self.data / "cases" / str(case_id) / "artifacts").resolve())))
        self.assertNotIn("evil", path.name)

    def test_fake_image_extension_rejected(self):
        from akiforensics.workbench.artifacts import (ArtifactStore,
                                                      ArtifactValidationError)
        arts = ArtifactStore(self.data)
        with self.assertRaises(ArtifactValidationError):
            arts.ingest(io.BytesIO(b"not an image"), uuid.uuid4(),
                        "screenshot", "shot.png")

    def test_interrupted_blob_write_is_not_referenced(self):
        from akiforensics.workbench.artifacts import (ArtifactStore,
                                                      ArtifactValidationError)

        def broken_stream():
            yield b"{" * 10
            raise OSError("disk yanked")

        arts = ArtifactStore(self.data)
        with self.assertRaises(Exception):
            arts.ingest(broken_stream(), uuid.uuid4(), "measurement_json",
                        "x.json")
        # nothing resolvable was left behind
        leftovers = list((self.data / "cases").rglob("*")) if (
            self.data / "cases").exists() else []
        self.assertFalse([p for p in leftovers if p.is_file()])


if __name__ == "__main__":
    unittest.main()
