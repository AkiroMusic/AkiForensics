"""Managed artifact files: hashed, opaque, atomic, never user paths."""

from __future__ import annotations

import hashlib
import io
import json
import os
import uuid
from pathlib import Path
from typing import BinaryIO, Iterator

from .models import ArtifactKind, ArtifactRef
from .store import connect

CHUNK = 1 << 20
_EXT = {"image/png": "png", "image/jpeg": "jpg",
        "application/json": "json", "audio/wav": "wav",
        "audio/flac": "flac", "audio/mpeg": "mp3", "application/octet-stream": "bin"}
_INTERNAL = {"plot", "export_html", "export_json", "export_manifest", "export_bundle"}


class ArtifactError(RuntimeError):
    pass


class ArtifactNotFound(ArtifactError):
    pass


class ArtifactValidationError(ArtifactError):
    pass


class ArtifactStore:
    def __init__(self, data_dir: Path, *, max_image_bytes: int = 20 * 1024 * 1024,
                 max_image_pixels: int = 25_000_000,
                 max_audio_bytes: int = 512 * 1024 * 1024):
        self.data_dir = Path(data_dir)
        self.max_image_bytes = max_image_bytes
        self.max_image_pixels = max_image_pixels
        self.max_audio_bytes = max_audio_bytes

    # -- public -----------------------------------------------------------
    def ingest(self, stream: BinaryIO | Iterator[bytes], case_id: uuid.UUID,
               kind: ArtifactKind, display_name: str, *,
               media_type: str | None = None,
               max_bytes: int | None = None) -> ArtifactRef:
        artifact_id = uuid.uuid4()
        limit = max_bytes or (self.max_audio_bytes if kind == "audio_source"
                              else self.max_image_bytes)
        tmp_dir = self.data_dir / "tmp"
        tmp_dir.mkdir(parents=True, exist_ok=True)
        tmp_path = tmp_dir / f"{artifact_id}.part"
        digest = hashlib.sha256()
        size = 0
        try:
            with open(tmp_path, "wb") as out:
                for chunk in _iter_chunks(stream):
                    size += len(chunk)
                    if size > limit:
                        raise ArtifactValidationError(
                            f"artifact exceeds the {limit}-byte limit")
                    digest.update(chunk)
                    out.write(chunk)
            sha = digest.hexdigest()
            detected = self._validate(kind, tmp_path, size, media_type)
            rel = Path("cases") / str(case_id) / "artifacts" / \
                f"{artifact_id}.{_EXT.get(detected, 'bin')}"
            final = self.data_dir / rel
            final.parent.mkdir(parents=True, exist_ok=True)
            os.replace(tmp_path, final)
        except BaseException:
            tmp_path.unlink(missing_ok=True)
            raise
        conn = connect(self.data_dir)
        try:
            with conn:
                conn.execute(
                    "INSERT INTO artifacts(id, case_id, sha256, media_type,"
                    " bytes, kind, parent_artifact_id, rel_path)"
                    " VALUES (?,?,?,?,?,?,?,?)",
                    (str(artifact_id), str(case_id), sha, detected, size,
                     kind, None, str(rel)))
        finally:
            conn.close()
        return ArtifactRef(id=artifact_id, case_id=case_id, sha256=sha,
                           media_type=detected, bytes=size, kind=kind)

    def resolve(self, artifact_id: uuid.UUID) -> Path:
        conn = connect(self.data_dir)
        try:
            row = conn.execute(
                "SELECT rel_path FROM artifacts WHERE id=?",
                (str(artifact_id),)).fetchone()
        finally:
            conn.close()
        if row is None:
            raise ArtifactNotFound(str(artifact_id))
        path = (self.data_dir / row["rel_path"]).resolve()
        root = (self.data_dir / "cases").resolve()
        if not str(path).startswith(str(root)):
            raise ArtifactError("artifact path escaped the data root")
        if not path.is_file():
            raise ArtifactNotFound(str(artifact_id))
        return path

    def ref(self, artifact_id: uuid.UUID) -> ArtifactRef:
        conn = connect(self.data_dir)
        try:
            row = conn.execute(
                "SELECT * FROM artifacts WHERE id=?", (str(artifact_id),)
            ).fetchone()
        finally:
            conn.close()
        if row is None:
            raise ArtifactNotFound(str(artifact_id))
        return ArtifactRef(id=uuid.UUID(row["id"]),
                           case_id=uuid.UUID(row["case_id"]),
                           sha256=row["sha256"], media_type=row["media_type"],
                           bytes=row["bytes"], kind=row["kind"],
                           parent_artifact_id=(uuid.UUID(row["parent_artifact_id"])
                                               if row["parent_artifact_id"] else None))

    def read_bytes(self, artifact_id: uuid.UUID) -> bytes:
        return self.resolve(artifact_id).read_bytes()

    # -- internals --------------------------------------------------------
    def _validate(self, kind: ArtifactKind, path: Path, size: int,
                  media_type: str | None) -> str:
        if kind == "screenshot":
            return self._image_type(path, size)
        if kind == "measurement_json":
            if size > self.max_image_bytes:
                raise ArtifactValidationError("measurement file too large")
            try:
                json.loads(path.read_text(encoding="utf-8"))
            except (UnicodeDecodeError, json.JSONDecodeError) as exc:
                raise ArtifactValidationError("measurement file is not JSON") from exc
            return "application/json"
        if kind in _INTERNAL:
            return media_type or "application/octet-stream"
        if kind == "audio_source":
            if media_type and media_type.startswith("audio/"):
                return media_type
            return "application/octet-stream"
        raise ArtifactValidationError(f"unsupported artifact kind {kind}")

    def _image_type(self, path: Path, size: int) -> str:
        from PIL import Image
        if size > self.max_image_bytes:
            raise ArtifactValidationError("screenshot too large")
        try:
            with Image.open(path) as img:
                fmt = (img.format or "").upper()
                pixels = img.width * img.height
                if pixels > self.max_image_pixels:
                    raise ArtifactValidationError("screenshot exceeds pixel limit")
        except ArtifactValidationError:
            raise
        except Exception as exc:
            raise ArtifactValidationError("not a readable image") from exc
        if fmt == "PNG":
            return "image/png"
        if fmt in ("JPEG", "MPO"):
            return "image/jpeg"
        raise ArtifactValidationError(f"unsupported image format {fmt or '?'}")


def _iter_chunks(stream):
    if hasattr(stream, "read"):
        while True:
            chunk = stream.read(CHUNK)
            if not chunk:
                return
            yield chunk
    else:
        yield from stream
