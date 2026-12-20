"""Fixed-snapshot export: bilingual HTML, JSON, manifest, atomic publish.

Exports are built from an immutable case revision, never from the UI cache.
Files are staged, hashed, and the manifest is written last; a failed build
leaves older exports untouched and never marks them current.
"""

from __future__ import annotations

import base64
import hashlib
import html as _html
import json
import shutil
import uuid
from datetime import datetime, timezone
from pathlib import Path

from .artifacts import ArtifactStore
from .models import CaseSnapshot, ExportRef
from .store import CaseStore, connect

_PLOT_NAMES = {0: "figure-1.png", 1: "figure-2.png", 2: "figure-3.png"}


class ExportError(RuntimeError):
    pass


class ExportService:
    def __init__(self, data_dir: Path, store: CaseStore,
                 artifacts: ArtifactStore):
        self.data_dir = Path(data_dir)
        self.store = store
        self.artifacts = artifacts

    def build(self, case_id: uuid.UUID, revision: int) -> ExportRef:
        try:
            snapshot = self.store.get(case_id, revision)
        except Exception as exc:
            raise ExportError(f"export failed: {exc}") from exc
        export_id = uuid.uuid4()
        case_dir = self.data_dir / "cases" / str(case_id)
        final = case_dir / "exports" / f"r{revision}"
        staging = case_dir / "exports" / f".staging-{export_id}"
        staging.mkdir(parents=True, exist_ok=False)
        try:
            snapshot_json = snapshot.model_dump_json(indent=2)
            _write_text(staging / "case.json", snapshot_json)
            html_text = self._render_html(snapshot)
            _write_text(staging / "report.html", html_text)
            manifest = {
                "export_id": str(export_id),
                "case_id": str(case_id),
                "case_revision": revision,
                "software": snapshot.versions.software,
                "thresholds": snapshot.versions.thresholds,
                "evidence_model": snapshot.versions.evidence_model,
                "workbench_schema": snapshot.versions.workbench_schema,
                "review_protocol": snapshot.versions.review_protocol,
                "generated_at": datetime.now(timezone.utc).isoformat(),
                "snapshot_sha256": _sha(snapshot_json),
                "files": {
                    "case.json": _sha(snapshot_json),
                    "report.html": _sha(html_text),
                },
            }
            _write_text(staging / "manifest.json",
                        json.dumps(manifest, ensure_ascii=False, indent=2))
            # publish atomically: manifest written last inside the final dir
            final.mkdir(parents=True, exist_ok=True)
            for name in ("case.json", "report.html"):
                (staging / name).replace(final / name)
            (staging / "manifest.json").replace(final / "manifest.json")
        except Exception as exc:
            shutil.rmtree(staging, ignore_errors=True)
            if not (final / "manifest.json").is_file():
                shutil.rmtree(final, ignore_errors=True)
            raise ExportError(f"export failed: {exc}") from exc
        shutil.rmtree(staging, ignore_errors=True)

        ref = ExportRef(export_id=export_id, case_id=case_id,
                        case_revision=revision,
                        snapshot_sha256=manifest["snapshot_sha256"],
                        state="published",
                        artifact_ids=[])
        self._record(ref)
        return ref

    def path(self, export_id: uuid.UUID, name: str) -> Path:
        row = self._row(export_id)
        if name not in ("case.json", "report.html", "manifest.json"):
            raise ExportError("unsupported export file")
        path = (self.data_dir / "cases" / row["case_id"] / "exports" /
                f"r{row['case_revision']}" / name).resolve()
        if not str(path).startswith(str((self.data_dir / "cases").resolve())):
            raise ExportError("export path escaped the data root")
        if not path.is_file():
            raise ExportError("export file is missing")
        return path

    # -- internals --------------------------------------------------------
    def _render_html(self, snap: CaseSnapshot) -> str:
        esc = _html.escape
        plots = ""
        for index, artifact_id in enumerate(
                (snap.analysis.plot_artifact_ids if snap.analysis else [])[:3]):
            try:
                data = base64.b64encode(
                    self.artifacts.read_bytes(artifact_id)).decode("ascii")
            except Exception:
                continue
            plots += (f'<figure><img alt="plot {index + 1}" '
                      f'src="data:image/png;base64,{data}"></figure>')
        verdict = (snap.analysis.legacy_assessment if snap.analysis else {}) or {}
        evidence_rows = ""
        for ev in snap.evidence:
            for obs in ev.observations:
                evidence_rows += (
                    f"<tr><td>{esc(obs.feature)}</td>"
                    f"<td>{esc(obs.outcome)}</td>"
                    f"<td>{'' if obs.value is None else esc(str(obs.value))}"
                    f" {esc(obs.unit or '')}</td>"
                    f"<td>{esc(obs.reading_method)}</td>"
                    f"<td>{esc(obs.note or '')}</td></tr>")
        comparison_rows = "".join(
            f"<tr><td>{esc(c.result)}</td><td>{esc(c.strength)}</td>"
            f"<td>{esc(c.reason)}</td></tr>" for c in snap.comparisons)
        assessment = snap.assessment
        assessment_html = ""
        if assessment is not None:
            assessment_html = (
                f"<p><strong>{esc(assessment.status)}</strong> — "
                f"{esc(assessment.explanation)}</p>")
        return f"""<!DOCTYPE html><html lang="zh"><head><meta charset="utf-8">
<title>AkiForensics 案件报告 r{snap.revision}</title><style>
body{{background:#0d1117;color:#d9e1ea;font-family:"Segoe UI","Microsoft YaHei",sans-serif;margin:0}}
.page{{max-width:900px;margin:0 auto;background:#151b23;padding:36px 44px}}
h1{{color:#6cb2ff;border-bottom:3px solid #6cb2ff;padding-bottom:.3em}}
table{{border-collapse:collapse;width:100%;font-size:.9em;margin:10px 0}}
th,td{{border:1px solid #2a3441;padding:5px 8px;text-align:left}}
th{{background:#1c242e}}img{{max-width:100%;border:1px solid #2a3441}}
.muted{{color:#8a97a6}}code{{background:#0f1620;padding:1px 5px}}</style></head>
<body><div class="page">
<h1>AkiForensics 案件报告 · rev {snap.revision}</h1>
<p class="muted">{esc(snap.source.display_name)} · {esc(snap.source.sha256[:16])}… · 
{snap.source.duration_s:.1f} s · {snap.source.sample_rate} Hz · 
{snap.versions.software} / thresholds {esc(snap.versions.thresholds)}</p>
<h2>当前判断</h2>
<p><code>{esc(str(verdict.get("verdict", "—")))}</code></p>
<p class="muted">{esc(str(verdict.get("positive_evidence", "")))}</p>
<p class="muted">{esc(str(verdict.get("disclaimer", "")))}</p>
<h2>人工证据</h2>
<table><tr><th>项目</th><th>结果</th><th>读数</th><th>读取方式</th><th>备注</th></tr>
{evidence_rows or "<tr><td colspan=5>尚无人工证据</td></tr>"}</table>
<h2>比对</h2>
<table><tr><th>结果</th><th>强度</th><th>依据</th></tr>
{comparison_rows or "<tr><td colspan=3>无可比测量</td></tr>"}</table>
<h2>解释</h2>{assessment_html or "<p class=muted>尚无解释</p>"}
<h2>图表</h2>{plots or "<p class=muted>无图表</p>"}
<p class="muted">本报告绑定案件 revision {snap.revision}；原始音频与 API 凭据不在报告中。</p>
</div></body></html>"""

    def _record(self, ref: ExportRef) -> None:
        conn = connect(self.data_dir)
        try:
            with conn:
                conn.execute(
                    "INSERT INTO exports(export_id, case_id, case_revision,"
                    " snapshot_sha256, state, payload_json, created_at)"
                    " VALUES (?,?,?,?,?,?,?)",
                    (str(ref.export_id), str(ref.case_id),
                     ref.case_revision, ref.snapshot_sha256, ref.state,
                     ref.model_dump_json(),
                     datetime.now(timezone.utc).isoformat()))
        finally:
            conn.close()

    def _row(self, export_id: uuid.UUID):
        conn = connect(self.data_dir)
        try:
            row = conn.execute("SELECT * FROM exports WHERE export_id=?",
                               (str(export_id),)).fetchone()
        finally:
            conn.close()
        if row is None:
            raise ExportError(f"unknown export {export_id}")
        return row


def _write_text(path: Path, text: str) -> None:
    # newline="" keeps file bytes identical to the hashed string on Windows
    with open(path, "w", encoding="utf-8", newline="") as fh:
        fh.write(text)


def _sha(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()
