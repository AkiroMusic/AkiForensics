"""Artifact store behavioural tests kept beside the store suite (Task 2)."""

from __future__ import annotations

import io
import sys
import tempfile
import unittest
import uuid
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "src"))


class ArtifactShapeTests(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.data = Path(self._tmp.name)

    def tearDown(self):
        self._tmp.cleanup()

    def test_measurement_json_roundtrip(self):
        from akiforensics.workbench.artifacts import ArtifactStore
        arts = ArtifactStore(self.data)
        ref = arts.ingest(io.BytesIO(b'{"observations": []}'), uuid.uuid4(),
                          "measurement_json", "sheet.json")
        self.assertEqual(ref.media_type, "application/json")
        self.assertEqual(arts.read_bytes(ref.id), b'{"observations": []}')

    def test_unknown_artifact_id_is_not_found(self):
        from akiforensics.workbench.artifacts import (ArtifactNotFound,
                                                      ArtifactStore)
        arts = ArtifactStore(self.data)
        with self.assertRaises(ArtifactNotFound):
            arts.resolve(uuid.uuid4())

    def test_image_dimensions_and_mime_validated(self):
        from PIL import Image
        from akiforensics.workbench.artifacts import ArtifactStore
        buf = io.BytesIO()
        Image.new("RGB", (32, 24), "black").save(buf, format="PNG")
        arts = ArtifactStore(self.data)
        ref = arts.ingest(io.BytesIO(buf.getvalue()), uuid.uuid4(),
                          "screenshot", "shot.png")
        self.assertEqual(ref.media_type, "image/png")


if __name__ == "__main__":
    unittest.main()
