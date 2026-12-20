"""HTTP endpoints (design §10). All mutations are revision-checked."""

from __future__ import annotations

import shutil
import tempfile
import uuid
from datetime import datetime, timezone
from pathlib import Path

from fastapi import APIRouter, File, Form, Request, UploadFile
from fastapi.responses import FileResponse, JSONResponse
from pydantic import BaseModel, SecretStr

from .. import __version__ as software_version
from .. import config as legacy_config
from .. import decode
from .ai import AIError, ConsentError
from .analysis import AnalysisError
from .artifacts import (ArtifactError, ArtifactNotFound,
                        ArtifactValidationError)
from .models import (AnalysisSettings, CaseVersions, MutationContext,
                     SourceAsset, WorkbenchSettings)
from .service import WorkflowError
from .store import CaseNotFound, StaleRevision

router = APIRouter()


def _state(request: Request):
    return request.app.state


def _error_handler(exc: Exception) -> JSONResponse:
    if isinstance(exc, StaleRevision):
        return JSONResponse(status_code=409, content={
            "error": "stale_revision", "current_revision": exc.current,
            "message": str(exc)})
    if isinstance(exc, (CaseNotFound, ArtifactNotFound)):
        return JSONResponse(status_code=404,
                            content={"error": "case_not_found",
                                     "message": str(exc)})
    if isinstance(exc, WorkflowError):
        return JSONResponse(status_code=409,
                            content={"error": "workflow", "message": str(exc)})
    if isinstance(exc, ConsentError):
        return JSONResponse(status_code=409,
                            content={"error": "consent", "message": str(exc)})
    if isinstance(exc, AIError):
        return JSONResponse(status_code=424,
                            content={"error": "provider", "message": str(exc)})
    if isinstance(exc, (ArtifactValidationError, AnalysisError)):
        return JSONResponse(status_code=422,
                            content={"error": "invalid_input",
                                     "message": str(exc)})
    if isinstance(exc, (ValueError, decode.DecodeError)):
        return JSONResponse(status_code=422,
                            content={"error": "invalid_request",
                                     "message": str(exc)})
    return JSONResponse(status_code=500,
                        content={"error": "internal", "message": str(exc)})


def _context(payload: dict) -> MutationContext:
    ctx = payload.get("context") or {}
    return MutationContext(expected_revision=int(ctx["expected_revision"]),
                           request_id=uuid.UUID(str(ctx["request_id"])))


def _versions() -> CaseVersions:
    cfg = legacy_config.load()
    return CaseVersions(software=software_version,
                        thresholds=cfg["meta"]["version"],
                        evidence_model="3", workbench_schema=1,
                        review_protocol=2, prompt_revision="p1")


def _analysis_settings(settings: WorkbenchSettings) -> AnalysisSettings:
    cfg = legacy_config.load()
    return AnalysisSettings(
        thresholds={"meta": cfg["meta"], "beatgrid": cfg["beatgrid"]},
        thresholds_version=cfg["meta"]["version"],
        software_version=software_version,
        limits={"max_seconds": settings.max_audio_seconds,
                "max_channels": 2,
                "max_bytes": settings.max_audio_bytes})


@router.get("/health")
def health(request: Request):
    return {"status": "ok", "software": software_version}


@router.post("/cases")
async def import_case(request: Request, file: UploadFile = File(...),
                      request_id: str = Form(...),
                      mode: str = Form("investigation")):
    if mode not in ("investigation", "independent_review"):
        return JSONResponse(status_code=422, content={
            "error": "invalid_request", "message": f"unsupported mode {mode}"})
    st = _state(request)
    settings: WorkbenchSettings = st.settings
    data_dir: Path = st.data_dir
    tmp_dir = data_dir / "tmp"
    tmp_dir.mkdir(parents=True, exist_ok=True)
    tmp_path = tmp_dir / f"upload-{uuid.uuid4()}.bin"
    try:
        with open(tmp_path, "wb") as out:
            total = 0
            while True:
                chunk = await file.read(1 << 20)
                if not chunk:
                    break
                total += len(chunk)
                if total > settings.max_audio_bytes:
                    return JSONResponse(status_code=413, content={
                        "error": "too_large",
                        "message": "audio exceeds the workbench byte limit"})
                out.write(chunk)
        info = decode.probe(str(tmp_path))
        audio = next((s for s in info["streams"]
                      if s.get("codec_type") == "audio"), None)
        if audio is None:
            raise ValueError("upload has no audio stream")
        channels = int(audio.get("channels") or 0)
        duration = float(info.get("format", {}).get("duration") or 0)
        if channels > 2:
            raise ValueError("workbench accepts mono/stereo only; "
                             "use the legacy CLI for multichannel files")
        if duration > settings.max_audio_seconds:
            raise ValueError("audio exceeds the workbench duration limit")
        case_id = uuid.uuid4()
        with open(tmp_path, "rb") as fh:
            ref = st.artifacts.ingest(fh, case_id, "audio_source",
                                      file.filename or "audio",
                                      media_type=f"audio/{audio.get('codec_name', 'unknown')}")
        source = SourceAsset(
            id=uuid.uuid4(), sha256=ref.sha256, bytes=ref.bytes,
            display_name=(file.filename or "audio")[:255], artifact_id=ref.id,
            format=str(audio.get("codec_name") or "unknown"),
            sample_rate=int(audio["sample_rate"]), channels=channels,
            channel_layout=str(audio.get("channel_layout") or "unknown"),
            duration_s=duration)
        now = datetime.now(timezone.utc)
        from .models import CaseSnapshot
        snapshot = CaseSnapshot(
            case_id=case_id, revision=0, mode=mode, status="imported",
            source=source, analysis=None, tasks=[], evidence=[],
            comparisons=[], assessment=None, versions=_versions(),
            active_task_id=None, created_at=now, updated_at=now)
        from .service import _payload_sha
        created = st.store.create_case(
            case_id, snapshot, mode, uuid.UUID(request_id),
            _payload_sha({"command": "import", "mode": mode,
                          "sha256": ref.sha256, "name": source.display_name}))
        return created.model_dump(mode="json")
    except Exception as exc:  # noqa: BLE001 - mapped explicitly
        return _error_handler(exc)
    finally:
        tmp_path.unlink(missing_ok=True)


@router.get("/cases")
def list_cases(request: Request):
    st = _state(request)
    return [c.model_dump(mode="json") for c in st.store.list_cases()]


@router.get("/cases/{case_id}")
def get_case(request: Request, case_id: uuid.UUID):
    st = _state(request)
    try:
        return st.store.get(case_id).model_dump(mode="json")
    except Exception as exc:  # noqa: BLE001
        return _error_handler(exc)


@router.get("/cases/{case_id}/revisions/{revision}")
def get_revision(request: Request, case_id: uuid.UUID, revision: int):
    st = _state(request)
    try:
        return st.store.get(case_id, revision).model_dump(mode="json")
    except Exception as exc:  # noqa: BLE001
        return _error_handler(exc)


@router.post("/cases/{case_id}/analysis")
def start_analysis(request: Request, case_id: uuid.UUID,
                   payload: dict):
    st = _state(request)
    try:
        ctx = _context(payload)
        head = st.store.get(case_id)
        if head.analysis is not None:
            raise WorkflowError("analysis already exists for this case")
        settings = _analysis_settings(st.settings)
        ref = st.runner.enqueue(
            "analysis", case_id, None, ctx.request_id,
            {"kind": "analysis",
             "source": head.source.model_dump(mode="json"),
             "settings": settings.model_dump(mode="json")})
        return {"job_id": str(ref.job_id), "state": ref.state}
    except Exception as exc:  # noqa: BLE001
        return _error_handler(exc)


@router.get("/jobs/{job_id}")
def get_job(request: Request, job_id: uuid.UUID):
    st = _state(request)
    try:
        return st.runner.get(job_id).model_dump(mode="json")
    except Exception as exc:  # noqa: BLE001
        return _error_handler(exc)


@router.post("/jobs/{job_id}/cancel")
def cancel_job(request: Request, job_id: uuid.UUID, payload: dict):
    st = _state(request)
    try:
        record = st.runner.cancel(job_id, uuid.UUID(str(payload.get("request_id"))))
        return record.model_dump(mode="json")
    except Exception as exc:  # noqa: BLE001
        return _error_handler(exc)


@router.get("/tasks/{task_id}/operator")
def operator_view(request: Request, task_id: uuid.UUID):
    st = _state(request)
    try:
        return st.service.operator_view(task_id).model_dump(mode="json")
    except Exception as exc:  # noqa: BLE001
        return _error_handler(exc)


@router.post("/tasks/{task_id}/advance")
def advance_task(request: Request, task_id: uuid.UUID, payload: dict):
    st = _state(request)
    try:
        ctx = _context(payload)
        snap = st.service.advance_task(task_id, ctx, payload["action"])
        return snap.model_dump(mode="json")
    except Exception as exc:  # noqa: BLE001
        return _error_handler(exc)


@router.get("/cases/{case_id}/offer")
def get_offer(request: Request, case_id: uuid.UUID):
    st = _state(request)
    try:
        head = st.store.get(case_id)
        offer = st.service.offer_next(head)
        return {"offer": offer.model_dump(mode="json") if offer else None}
    except Exception as exc:  # noqa: BLE001
        return _error_handler(exc)


@router.post("/cases/{case_id}/review-tasks")
def create_review(request: Request, case_id: uuid.UUID, payload: dict):
    st = _state(request)
    try:
        ctx = _context(payload)
        snap = st.service.create_review(
            case_id, ctx, payload["finding_id"],
            kind=payload.get("kind", "rx_spectral"),
            allow_more=bool(payload.get("allow_more", False)))
        return snap.model_dump(mode="json")
    except Exception as exc:  # noqa: BLE001
        return _error_handler(exc)


@router.post("/tasks/{task_id}/artifacts")
async def attach_artifact(request: Request, task_id: uuid.UUID,
                          file: UploadFile = File(...),
                          request_id: str = Form(...),
                          expected_revision: int = Form(...),
                          kind: str = Form("screenshot")):
    st = _state(request)
    try:
        if kind not in ("screenshot", "measurement_json"):
            raise ValueError(f"unsupported artifact kind {kind}")
        case = _case_for_task(st, task_id)
        ref = st.artifacts.ingest(file.file, case.case_id, kind,
                                  file.filename or kind)
        ctx = MutationContext(expected_revision=expected_revision,
                              request_id=uuid.UUID(request_id))
        snap = st.service.attach_material(task_id, ctx, ref.id)
        return {"artifact": ref.model_dump(mode="json"),
                "snapshot": snap.model_dump(mode="json")}
    except Exception as exc:  # noqa: BLE001
        return _error_handler(exc)


@router.get("/tasks/{task_id}/materials")
def list_materials(request: Request, task_id: uuid.UUID):
    from .store import connect
    st = _state(request)
    try:
        head = _case_for_task(st, task_id)
        conn = connect(st.data_dir)
        try:
            rows = conn.execute(
                "SELECT id, kind, media_type, bytes FROM artifacts"
                " WHERE case_id=? ORDER BY rowid", (str(head.case_id),)
            ).fetchall()
        finally:
            conn.close()
        return [dict(r) for r in rows if r["kind"] in
                ("screenshot", "measurement_json")]
    except Exception as exc:  # noqa: BLE001
        return _error_handler(exc)


@router.post("/tasks/{task_id}/consent")
def create_consent(request: Request, task_id: uuid.UUID, payload: dict):
    st = _state(request)
    try:
        consent = st.service.create_consent(
            task_id, [uuid.UUID(a) for a in payload["artifact_ids"]],
            list(payload.get("purposes") or ["extraction"]))
        return consent.model_dump(mode="json")
    except Exception as exc:  # noqa: BLE001
        return _error_handler(exc)


@router.post("/tasks/{task_id}/extractions")
def request_extraction(request: Request, task_id: uuid.UUID, payload: dict):
    st = _state(request)
    try:
        ctx = _context(payload)
        snap = st.service.request_extraction(
            task_id, ctx, uuid.UUID(str(payload["consent_id"])), st.gateway)
        draft = st.service.latest_draft(task_id)
        return {"snapshot": snap.model_dump(mode="json"),
                "draft_id": str(draft.draft_id)}
    except Exception as exc:  # noqa: BLE001
        return _error_handler(exc)


@router.get("/tasks/{task_id}/draft")
def latest_draft(request: Request, task_id: uuid.UUID):
    st = _state(request)
    try:
        return st.service.latest_draft(task_id).model_dump(mode="json")
    except Exception as exc:  # noqa: BLE001
        return _error_handler(exc)


@router.get("/drafts/{draft_id}")
def get_draft(request: Request, draft_id: uuid.UUID):
    st = _state(request)
    try:
        return st.service.get_draft(draft_id).model_dump(mode="json")
    except Exception as exc:  # noqa: BLE001
        return _error_handler(exc)


@router.post("/tasks/{task_id}/confirm")
def confirm_draft(request: Request, task_id: uuid.UUID, payload: dict):
    st = _state(request)
    try:
        from .models import ConfirmDraft
        command = ConfirmDraft(
            context=_context(payload),
            draft_id=uuid.UUID(str(payload["draft_id"])),
            accepted_observation_ids=list(payload.get("accepted_observation_ids") or []),
            unknown_observation_ids=list(payload.get("unknown_observation_ids") or []),
            corrections=dict(payload.get("corrections") or {}),
            deviations=str(payload.get("deviations") or ""))
        snap = st.service.confirm_draft(task_id, command)
        return snap.model_dump(mode="json")
    except Exception as exc:  # noqa: BLE001
        return _error_handler(exc)


@router.get("/artifacts/{artifact_id}/content")
def artifact_content(request: Request, artifact_id: uuid.UUID):
    st = _state(request)
    try:
        ref = st.artifacts.ref(artifact_id)
        path = st.artifacts.resolve(artifact_id)
        return FileResponse(str(path), media_type=ref.media_type,
                            filename=f"{ref.id}{Path(path).suffix}")
    except Exception as exc:  # noqa: BLE001
        return _error_handler(exc)


class ProviderPayload(BaseModel):
    base_url: str
    model_id: str
    api_key: str | None = None


@router.post("/cases/{case_id}/exports")
def create_export(request: Request, case_id: uuid.UUID, payload: dict):
    st = _state(request)
    try:
        st.store.get(case_id)  # existence
        target = int(payload.get("case_revision", 0))
        ref = st.exports.build(case_id, target)
        return ref.model_dump(mode="json")
    except Exception as exc:  # noqa: BLE001
        return _error_handler(exc)


@router.get("/exports/{export_id}/download")
def download_export(request: Request, export_id: uuid.UUID,
                    format: str = "html"):
    st = _state(request)
    try:
        name = {"html": "report.html", "json": "case.json",
                "manifest": "manifest.json"}.get(format)
        if name is None:
            raise ValueError(f"unsupported export format {format}")
        path = st.exports.path(export_id, name)
        media = {"html": "text/html", "json": "application/json",
                 "manifest": "application/json"}[format]
        return FileResponse(str(path), media_type=media, filename=name)
    except Exception as exc:  # noqa: BLE001
        return _error_handler(exc)


@router.post("/cases/{case_id}/interpretations")
def interpret(request: Request, case_id: uuid.UUID, payload: dict):
    st = _state(request)
    try:
        ctx = _context(payload)
        snap = st.service.apply_interpretation(
            case_id, ctx, uuid.UUID(str(payload["consent_id"])),
            [uuid.UUID(e) for e in payload.get("evidence_ids") or []],
            st.gateway)
        return snap.model_dump(mode="json")
    except Exception as exc:  # noqa: BLE001
        return _error_handler(exc)


@router.get("/settings/provider")
def get_provider(request: Request):
    st = _state(request)
    profile = st.settings_store.get_provider()
    if profile is None:
        return {"configured": False}
    return {"configured": True, "profile": profile.model_dump(mode="json")}


@router.put("/settings/provider")
def put_provider(request: Request, payload: ProviderPayload):
    st = _state(request)
    try:
        existing = st.settings_store.get_provider()
        profile_id = existing.profile_id if existing else uuid.uuid4()
        profile = st.settings_store.save_provider(
            profile_id, payload.base_url, payload.model_id,
            SecretStr(payload.api_key) if payload.api_key else None,
            text_capability="unknown", image_capability="unknown")
        return {"configured": True,
                "profile": profile.model_dump(mode="json")}
    except Exception as exc:  # noqa: BLE001
        return _error_handler(exc)


def _case_for_task(st, task_id: uuid.UUID):
    for summary in st.store.list_cases():
        head = st.store.get(summary.case_id)
        if any(t.task_id == task_id for t in head.tasks):
            return head
    raise WorkflowError(f"unknown task {task_id}")
