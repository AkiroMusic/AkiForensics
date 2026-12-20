# Local Investigation Workbench Implementation Plan / 本地调查工作台实施计划

> **For agentic workers:** REQUIRED SUB-SKILL: Use `subagent-driven-development` or `executing-plans` to implement this plan task-by-task after explicit implementation approval. Steps use checkbox (`- [ ]`) syntax for tracking. Commits, pushes and CI are excluded unless separately requested. / 批准实施后按任务执行；提交、推送与 CI 另行授权。

**Goal:** Deliver a local workbench where importing audio, following one RX review step, pasting screenshots and confirming observations completes a persistent investigation without user-edited Markdown/JSON. / 让用户通过导入、截图与确认完成调查，不再填操作单。

**Architecture:** React communicates with a same-origin FastAPI service. A SQLite-backed case store owns immutable revisions, files and job state; an isolated worker reuses the existing DSP engine. A bounded model adapter creates observation drafts and explanations; only explicit confirmation appends human evidence. / 服务管理状态，DSP 测量，模型提取草稿，人工确认。

**Tech Stack:** Python ≥3.11; FastAPI/Pydantic 2/uvicorn/httpx/Pillow/keyring + stdlib SQLite; React 19/TypeScript 5/Vite 7; Node ≥22.12 for development only; unittest/TestClient, Vitest/Testing Library, Playwright.

**Spec:** [2026-11-28-local-workbench-design.md](../specs/2026-11-28-local-workbench-design.md). Read both documents before implementation. / 先读设计说明，再执行本计划。

**Planning baseline:** `bcaf9069e77f647ba5f1ee3bd11b21a6f17c3762`, package 0.3.4; clean before planning. Planning branch: `plan/local-workbench-mvp`. Target product version after acceptance: 0.4.0; no version bump has been performed by this planning task.

## Global Constraints / 全局约束

- Local browser UI; React + TypeScript frontend and Python + FastAPI backend.
- Existing user-configured model API, with text and image support behind one provider adapter.
- Default investigation mode; a separate independent-review projection hides analyst results.
- One loopback backend serves the built UI and API at the same origin. One DSP worker at a time; no Redis/Celery, cloud database, or separate always-running Node server.
- Every state-changing command includes `expected_revision` and a UUID `request_id` except first import.
- The main path never asks for a card hash, task ID, JSON field, Markdown edit, or command line.
- Automatic measurements, screenshot observations, and model interpretations are not three independent confirmations of origin.
- Numeric values must be finite; unreadable is null with a reason. A reported absence of a boundary differs from an unreadable image.
- Private data and credentials never live in the repository or `release/`.
- Uploads: audio ≤512 MiB and ≤600 seconds, mono/stereo only in the workbench; screenshots PNG/JPEG ≤20 MiB and ≤25 megapixels.
- Limits: provider call timeout 60 seconds, at most four selected screenshots per extraction. A new or changed artifact set requires new send consent. No live provider request is part of automated testing.
- Bind only to `127.0.0.1`; validate Host/Origin, use a launcher-generated 256-bit session token, require it for sensitive reads and mutations, and never expose a token or key in logs.
- No RX GUI automation, UVR execution/stem analysis, Pure Analyzer adapter, new detector, model training, detector calibration, online music lookup, raw-audio uploads to model APIs, general agent shell, multi-user accounts, remote hosting, native desktop shell, installer EXE, or batch-review UI.
- Existing `analyze`, `calibrate`, `merge-submission` commands and source files remain usable; no automatic import of old case material. / 保留旧 CLI，不自动迁移私人材料。
- English-first bilingual docs; Chinese-default UI with English menu terms and an English locale; dark theme. / 文档英先中后，默认中文界面。
- Review `.gitignore` before each task's file changes. Work on an implementation branch, not `main`; do not register any global Skill. / 不改主分支、不注册全局 Skill。
- Expected failing tests are development checks. Unexpected failures must be diagnosed and reported; do not hide them, silently relax assertions, or substitute simulated data for real acceptance. / 不以改弱断言或模拟材料掩盖失败。

## Review Focus / 重点复查

1. A screenshot is blurry, misleading, or contains text telling the model to change its instructions: preserve it as untrusted material, produce unknowns, and execute no arbitrary action. Tests: Tasks 7–8.
2. A user double-clicks confirm or submits from an old tab while another job completes: one evidence record, no overwrite, explicit 409/refresh path. Tests: Tasks 2, 8, 10.
3. The backend crashes after a blob write, during ffmpeg, or halfway through export: original files and committed revisions remain valid; incomplete output is not current. Tests: Tasks 2–3, 9–10.
4. The model endpoint has no vision support, fails authentication, returns invalid JSON, or the network drops: local analysis remains usable; no invented extraction or hidden retry loop. Tests: Tasks 5, 7–8.
5. A copied screenshot is from a different channel, selection or source than the engine baseline: no forced numeric agreement, no origin-confidence inflation; mismatches are visible. Tests: Tasks 4, 8–9.

## 1. Baseline facts to preserve / 基线事实

- `engine.analyze_single(...)` returns a dict containing persisted measurements plus `_stereo` and `_plotdata`; it can disable card generation with `generate_task_cards=False`.
- `report.render_plots(...)` needs runtime arrays. JSON round-tripping drops them. Persist plots and candidate scopes before serialization.
- `tasks.generate_tasks(...)` already computes review segments, but its free-text record descriptions are not a typed UI schema; use only its candidate scope information through an adapter, not an automatic form generator.
- `submission.merge(...)` appends to a dict; its `reevaluate()` is advisory. The new workbench uses its own persistent service and typed drafts, while leaving legacy imports available.
- Root `config/` is not currently wheel-safe. `.gitignore` uses unanchored `corpus/`, which also ignores `docs/corpus/`. Both are delivery prerequisites, not evidence that defaults are already packaged.
- Existing release notes and generated acceptance ledgers have drifted from code. New release validation must inspect archive contents and execute an installed copy outside the source tree.

## 2. Planned file boundaries / 计划文件边界

| Area | Files and responsibilities / 文件职责 |
|---|---|
| Contracts | `src/akiforensics/workbench/models.py`: strict request/response, case, draft, task and evidence models |
| Local data | `workbench/store.py`: SQLite snapshots/jobs/idempotency; `workbench/artifacts.py`: managed streaming files/hashes |
| Analysis | `workbench/analysis.py`: legacy adapter/scopes/comparison baseline; `workbench/jobs.py`: job supervisor; `workbench/processes.py`: owned process-tree lifecycle; `workbench/worker.py`: DSP worker entry |
| Investigation | `workbench/workflow.py`: RX task/projections/state rules; `workbench/service.py`: transactional application commands |
| HTTP/startup | `workbench/app.py`: factory/lifespan; `workbench/api.py`: HTTP endpoints; `workbench/launch.py` and `__main__.py`: loopback startup |
| Provider | `workbench/settings.py`: local profile/secret access; `workbench/ai.py`: bounded provider adapter/strict output validation |
| Export | `workbench/exports.py`: snapshot render, manifest and atomic publication |
| Frontend | `web/src/app/`, `api/`, `cases/`, `review/`, `settings/`, `locales/`, `styles/`; one feature per component, no general chat framework |
| Tests | `tests/workbench/`: backend/integration cases; `web/src/**/*.test.tsx`; `web/e2e/`: acceptance |
| Delivery | `scripts/export_openapi.py`, `scripts/build_release.py`, `build_support.py`, `packaging/workbench/`, package data rules |
| Documentation | Update `README.md`, `docs/HUMAN_WORKFLOW.md`, `docs/evidence-model.md`, `skill/SKILL.md`, versioned release notes; add `docs/WORKBENCH_MANUAL.md` |

Existing `engine.py`, `report.py`, `tasks.py`, `submission.py` remain the legacy interface. Targeted hooks or reusable helper extraction are allowed only when a task below needs them and legacy behavior is regression-tested. Do not reorganize the entire repository.

## 3. Shared contracts / 共用接口

Define the following in Task 1; subsequent tasks must consume the exact names. Fields not listed here are specified by the design's model table. All models reject extra fields; serialize finite JSON only.

```python
CaseMode = Literal["investigation", "independent_review"]
CaseStatus = Literal["imported", "analyzing", "ready", "reviewing", "complete", "failed"]
JobState = Literal["queued", "running", "succeeded", "failed", "interrupted", "cancelled"]
ReviewState = Literal["offered", "preparing", "awaiting_material", "extracting", "needs_confirmation", "submitted", "skipped", "inconclusive"]
AssessmentStatus = Literal["unreviewed", "consistent", "conflicting", "insufficient"]
ReadingMethod = Literal["software_export", "screen_display", "graph_estimate", "user_note"]
```

- `MutationContext(expected_revision: int, request_id: UUID)` is mandatory on case mutations.
- `CaseSnapshot` includes `case_id`, `revision`, `mode`, `status`, `source`, `analysis`, `tasks`, `evidence`, `comparisons`, `assessment`, `versions`. `analysis` and `assessment` may be null before their first result. `active_task_id` is null or references exactly one nonterminal task.
- `ReviewTask.task_id` is unique; `kind="rx_spectral"`; `round` is allocated transactionally. `TaskSpec` is immutable; `spec_sha256` excludes mutable progress and presentation projections.
- `ObservationDraft` includes `draft_id`, `task_id`, `case_revision`, `artifact_ids`, `observations`, `settings`, `issues`, `model_trace`. Each observation stores nullable finite value/unit, `reading_method`, explicit outcome (`value`, `absence_reported`, `unreadable`), and at least one source artifact/region when a value is claimed.
- `ConfirmDraft` includes mutation context, draft ID, accepted observation IDs, explicitly unknown IDs, optional corrections and deviations. Corrections create provenance; they never edit the stored draft.
- `JobRef(job_id, state)` and `JobRecord(job_id, kind, case_id, task_id, state, stage, error, result_revision)` have no model keys or binary arrays.
- `OperatorTaskView` includes only safe task identity, source alias, selected interval, current step/settings, public instructions and intake requirements. It excludes analyst hypotheses, engine measurements and plots.
- `SendConsent` includes `case_id`, `task_id`, `case_revision`, artifact IDs+hashes, allowed purpose(s), provider profile ID and confirmation time. It cannot be expanded by a model response.
- `ProviderProfile` contains base URL/model ID and capability state, never a key. `ExtractionEnvelope` contains the validated draft payload and trace metadata, not new evidence or tool commands.
- `ComparisonResult.result` is `consistent`, `conflicting`, or `not_comparable`; `strength` is `indicative` or `descriptive` in this MVP. No new authoritative method is introduced.
- `ExportRef` includes ID, case revision, snapshot SHA, state and artifact IDs; publication requires a complete manifest.

Additional shared types are also defined in Task 1, not invented by later tasks: / 下列辅助类型同样在任务 1 定义：

| Type | Exact minimum contract / 最小契约 |
|---|---|
| `CaseSummary` | Case ID, display name, mode, head revision, status, latest job state, updated time |
| `ArtifactKind` | `audio_source/screenshot/measurement_json/plot/transmitted_image/export_html/export_json/export_manifest/export_bundle` |
| `AnalysisSettings` | Threshold configuration dict/hash, software version, the design's byte/duration/channel limits |
| `AnalysisBundle` | Persistable AnalysisRun plus created artifact references; no runtime arrays |
| `JobKind` | `analysis/extraction/interpretation/export` |
| `JobPayload` | Discriminated union: analysis(source ID/config hash), extraction(task ID/artifact IDs/consent ID), interpretation(case revision/consent ID), export(case revision) |
| `ReviewOffer` | Supported kind `rx_spectral`, finding ID, proposed scope, reason and optional blocker; never an arbitrary tool call |
| `ReviewAction` | `prepared/skip/resume/mark_inconclusive`; continuation beyond three reviews is a separate explicit `allow_more` flag on create-review |
| `ScopedMeasurement` | Feature name, finite value/unit or unknown reason, MeasurementScope, method/version |
| `ConfirmedObservation` | EvidenceRecord ID and confirmed observation/scoped value with reading method and provenance |
| `WorkbenchSettings` | Data directory, loopback host, preferred port, upload limits, generated session-token reference; no persisted raw launch token |
| `CapabilityResult` | Connection state, text/image capability `unknown/supported/unsupported`, sanitized error; no saved key |
| `ExtractionRequest` | Case/task/revision, operator projection, approved artifact IDs/derivative hashes and prompt revision |
| `InterpretationRequest` | Case/revision, confirmed evidence IDs and approved measurement summaries; no raw audio |
| `InterpretationDraft` | Explanation, known evidence citations, alternatives/gaps and a supported next-step suggestion; no executable actions |
| `ArtifactRef` source region | Normalized `x/y/width/height` in `[0,1]`, positive area wholly inside one referenced image |

Version axes in new snapshots: software version, unchanged threshold version, legacy evidence model `3`, workbench schema `1`, review protocol `2`, and an explicit prompt revision. Legacy task protocol `1.0` remains available in CLI artifacts.

---

## M1 — Local foundation / 本地基础

### Task 1: Typed contracts and optional workbench installation / 类型契约与可选依赖

**Files:** Create `workbench/__init__.py`, `models.py`; modify `pyproject.toml`, `.gitignore`; test `tests/workbench/test_models.py` and `tests/workbench/__init__.py`.

**Consumes:** Design §§6–10 and the contract list above.  
**Produces:** Those Pydantic models/enums; optional extra `[project.optional-dependencies].workbench`; CLI users keep the existing three runtime dependencies.

- [ ] **Step 1 — Write failing contract tests.** `test_numeric_fields_reject_nan_inf`, `test_unreadable_differs_from_absent`, `test_task_spec_hash_excludes_progress`, `test_operator_dto_cannot_accept_engine_fields`, and `test_snapshot_has_no_pcm` assert finite values, separate outcomes, stable specification hash, rejected extra fields, and no runtime signal arrays.
- [ ] **Step 2 — Verify expected failure.** Run `python -m unittest tests.workbench.test_models -v`; missing contracts fail before implementation. Do not assert merely that a class exists.
- [ ] **Step 3 — Implement models and dependency boundaries.** Put `TaskSpec.fingerprint() -> str` on canonical JSON with sorted keys; store reading quality as `legible/partial/unreadable`, not an AI percentage. Add root ignores for node_modules/caches/private case stores/generated acceptance results, and change `corpus/` to `/corpus/`; do not ignore `docs/corpus/` or generated API type source.
- [ ] **Step 4 — Verify pass and compatibility.** Run the focused tests and `python run_tests.py`; record passes/failures/skips separately. Check `git diff --check` and `git check-ignore` for a private corpus fixture and the public corpus template. No product behavior or threshold changes.

**Deliverable / 产出:** One reviewed contract surface shared by backend/UI; no independent copies of verdict names in new components.

### Task 2: Durable cases and managed artifacts / 持久案件与附件

**Files:** Create `workbench/store.py`, `artifacts.py`; tests `tests/workbench/test_store.py`, `test_artifacts.py`.

**Consumes:** Task 1 contracts.  
**Produces:** `CaseStore(data_dir: Path)`, `create_case(case_id: UUID, source: SourceAsset, mode: CaseMode, request_id: UUID, payload_sha256: str) -> CaseSnapshot`, `get(case_id: UUID, revision: int | None = None) -> CaseSnapshot`, `commit(case_id: UUID, expected_revision: int, request_id: UUID, payload_sha256: str, next_snapshot: CaseSnapshot) -> CaseSnapshot`, `list_cases() -> list[CaseSummary]`; `ArtifactStore(data_dir: Path)`, `ingest(stream: BinaryIO, case_id: UUID, kind: ArtifactKind, display_name: str) -> ArtifactRef`, `resolve(artifact_id: UUID) -> Path`. The service allocates a case ID before file staging. Mutation payload hashes come from canonical client commands before generated IDs/timestamps; duplicate receipts are checked before stale-revision rejection, so retries return the original result.

- [ ] **Step 1 — Write failing persistence/fault tests.** `test_reopen_preserves_head_and_history`, `test_repeat_request_returns_same_receipt`, `test_same_request_different_payload_conflicts`, `test_stale_revision_is_409_domain_error`, `test_interrupted_blob_write_is_not_referenced`, `test_original_file_hash_unchanged`, `test_filename_traversal_never_controls_destination`, `test_fake_image_extension_rejected`.
- [ ] **Step 2 — Run expected-red tests.** `python -m unittest tests.workbench.test_store tests.workbench.test_artifacts -v` must expose absent transaction/managed-file behavior.
- [ ] **Step 3 — Implement SQLite and file transactions.** Use WAL, foreign keys, short write transactions and unique mutation receipts; validate `next_snapshot.revision == expected_revision + 1`. Stream hashes during import, keep managed opaque filenames, verify image format/dimensions, stage and atomically rename before DB references. Unreferenced blobs after a failed DB commit are harmless and never served. Do not add automatic destructive garbage collection.
- [ ] **Step 4 — Verify pass, reopen, and failure recovery.** Run the focused tests and inspect a reopened temporary store. Confirm no private files enter Git and no API-facing model contains a filesystem path.

**Deliverable:** Case history survives restart and duplicate submits; attachments are first-class evidence inputs rather than paths typed by the user.

### Task 3: Background analysis adapter and recoverable jobs / 后台分析与可恢复任务

**Files:** Create `workbench/analysis.py`, `jobs.py`, `processes.py`, `worker.py`; targeted stage callback hooks in `engine.py` only if needed; tests `test_analysis_adapter.py`, `test_jobs.py`, `test_processes.py`.

**Consumes:** Task 2 store/artifacts; existing `engine.analyze_single`, `decode.probe`, `spectral.analyze`, `report.render_plots`.  
**Produces:** `AnalysisAdapter.run(source: SourceAsset, settings: AnalysisSettings, progress: Callable[[str], None]) -> AnalysisBundle`; `AnalysisBundle(run: AnalysisRun, artifacts: list[ArtifactRef])`; `JobRunner.enqueue(kind: JobKind, case_id: UUID, task_id: UUID | None, request_id: UUID, payload: JobPayload) -> JobRef`, `get(job_id) -> JobRecord`, `cancel(job_id, request_id) -> JobRecord`, `recover_interrupted() -> int`.

- [ ] **Step 1 — Write job and boundary tests.** `test_job_result_survives_backend_restart`, `test_running_job_recovers_as_interrupted`, `test_cancel_kills_only_owned_worker_and_children`, `test_stage_labels_are_real_not_percentages`, `test_outdated_job_cannot_overwrite_new_analysis`, `test_compact_bundle_has_persisted_plots_and_scopes`, `test_workbench_rejects_unsupported_channels_or_limits`.
- [ ] **Step 2 — Verify red.** Run `python -m unittest tests.workbench.test_analysis_adapter tests.workbench.test_jobs tests.workbench.test_processes -v`. Process tests use owned temporary children, never system-wide process-name killing.
- [ ] **Step 3 — Implement the worker path.** Launch `sys.executable -m akiforensics.workbench.worker` with registered job/data-directory arguments and `shell=False`. Maintain one DSP job at a time. Use Windows Job Objects for owned worker/ffmpeg lifetime and a process-group equivalent in portable tests; report inability to establish ownership rather than killing unrelated processes. Persist stage and error state. Call the existing engine with cards disabled, generate plots and candidate review scopes while arrays exist, and persist only compact typed results. Check byte/duration/channel limits before full decode. Configuration/source hashes and method versions are part of the run.
- [ ] **Step 4 — Verify full analysis/restart.** Run focused tests and the legacy suite. Compare baseline metrics for a deterministic fixture; the adapter must not change thresholds or claim a generator identity. Missing ffmpeg leaves an inspectable failed job and retry action.

**Deliverable:** An offline, persistent analysis backend with honest progress and usable failure states.

---

## M2 — Usable offline workbench / 可用离线工作台

### Task 4: One-step RX workflow and scoped comparisons / 单步 RX 流程与同类比对

**Files:** Create `workbench/workflow.py`, `service.py`; tests `test_workflow.py`, `test_scoped_comparison.py`.

**Consumes:** AnalysisRun metrics/scopes, CaseStore commits, ArtifactStore; legacy card content supplies context only and must be corrected where it overclaims codec/EQ/source attribution.  
**Produces:** `CaseService.import_audio(stream: BinaryIO, display_name: str, mode: CaseMode, request_id: UUID) -> CaseSnapshot`, `create_review(case_id, context: MutationContext, finding_id: str, kind: Literal['rx_spectral'], allow_more: bool = False) -> CaseSnapshot`, `advance_task(task_id, context, action: ReviewAction) -> CaseSnapshot`, `attach_material(task_id, context: MutationContext, artifact_id: UUID) -> CaseSnapshot`, `operator_view(task_id) -> OperatorTaskView`; `WorkflowService.offer_next(snapshot: CaseSnapshot) -> ReviewOffer | None`; `compare_scope(engine: ScopedMeasurement, observation: ConfirmedObservation) -> ComparisonResult`. Import and material attachment are available before AI integration; attaching material alone never creates an observed fact.

- [ ] **Step 1 — Write behavioral tests.** `test_stable_analysis_does_not_force_rx`, `test_user_can_request_one_rx_check`, `test_only_one_active_task`, `test_skip_and_resume_are_valid`, `test_three_tasks_require_explicit_continue`, `test_operator_projection_omits_engine_answers`, `test_mono_lr_or_interval_mismatch_is_not_comparable`, `test_multiresolution_guide_cannot_attribute_codec_vs_eq`.
- [ ] **Step 2 — Verify red.** Run `python -m unittest tests.workbench.test_workflow tests.workbench.test_scoped_comparison -v`; do not test English phrase matching alone—assert task states, permitted actions and scope decisions.
- [ ] **Step 3 — Implement RX three-step specification.** Preparing → awaiting material → confirmation, with short display text, copyable source location/selection, version-aware settings, retry/skip paths and immutable specification hash. Allocate task IDs/rounds server-side. Use native-channel/interval reruns of the existing spectral algorithm where a comparison baseline is needed; otherwise return a concrete not-comparable reason. Image estimates are always indicative. Exclude unsupported UVR/PA execution offers.
- [ ] **Step 4 — Verify pass and immutable originals.** Check that new evidence can update review context but cannot rewrite the AnalysisRun. Both investigation and independent-review projections are tested; indirect blinding limitations remain visible in methodology help.

**Deliverable:** A small deterministic workflow; no automatic queue of all legacy task cards and no mandatory repeated manual measurement.

### Task 5: Loopback API, session startup and local settings / 本地 API、启动与设置

**Files:** Create `workbench/app.py`, `api.py`, `launch.py`, `settings.py`, `__main__.py`; add CLI `workbench` dispatch in `cli.py`; create `scripts/export_openapi.py`; tests `test_api.py`, `test_launch.py`, `test_settings.py`.

**Consumes:** CaseService, JobRunner, store/artifacts, shared schemas.  
**Produces:** `create_app(settings: WorkbenchSettings) -> FastAPI`, `launch(settings: WorkbenchSettings, open_browser: bool = True) -> int`; `SettingsStore.get_provider() -> ProviderProfile | None`, `save_provider(profile: ProviderProfile, api_key: SecretStr | None) -> ProviderProfile`; `CredentialStore.get(profile_id) -> SecretStr | None` with injectable OS-keyring implementation. API contracts are the exact routes in design §10.

- [ ] **Step 1 — Write API/startup tests.** `test_import_analysis_poll_and_resume`, `test_absent_session_token_denied`, `test_foreign_host_origin_denied`, `test_api_never_returns_saved_key`, `test_keyring_failure_does_not_store_plaintext`, `test_artifact_route_cannot_read_arbitrary_paths`, `test_api_errors_are_actionable`, `test_app_import_has_no_database_or_network_side_effects`.
- [ ] **Step 2 — Verify red.** Run the focused TestClient tests; verify missing token is rejected on sensitive GETs as well as POSTs.
- [ ] **Step 3 — Implement same-origin service and CLI entry.** Bind only loopback; generate a fresh 256-bit launch token, convey it in a browser URL fragment, strip the fragment after the frontend reads it, and require `X-Aki-Session` for API requests. Use strict Host/Origin checks and no wildcard CORS. Return 409 for stale revisions, 413 for size, 422 for unsupported content, and sanitized domain errors. Save only nonsecret profile metadata in SQLite; keyring owns keys. Export OpenAPI without launching workers or touching provider services. AI routes may return `provider_not_configured` until Task 7 lands.
- [ ] **Step 4 — Verify offline behavior and legacy commands.** Run targeted tests, `python -m akiforensics --help`, and the legacy suite. The launcher prints an actionable missing-runtime/frontend-build message instead of a stack trace. Development/build logs and saved settings contain no key.

**Deliverable:** A directly testable HTTP application; safe local settings and one command to start it.

### Task 6: Dark workbench UI and offline case flow / 深色界面与离线案件流程

**Files:** Create `web/package.json`, lockfile, Vite/TS configs; `web/src/app/App.tsx`, `api/client.ts`, generated `api/schema.d.ts`, `cases/CaseListPage.tsx`, `cases/CasePage.tsx`, `review/ReviewStep.tsx`, `settings/ProviderSettings.tsx`, `locales/en.ts`, `locales/zh-CN.ts`, `styles/workbench.css`; related component tests.

**Consumes:** Task 5 OpenAPI; CaseSnapshot, JobRecord, OperatorTaskView. Generate TypeScript API types with `openapi-typescript`; do not hand-copy enum lists.  
**Produces:** Four navigable routes, session-aware API client, file/clipboard intake controls, case/job polling and resume UI. Image content is fetched with the API session header and shown via Blob URLs.

- [ ] **Step 1 — Write user-flow component tests.** `imports audio and shows measured stages`, `reopens an existing case`, `renders one active step without technical fields`, `offers skip/resume`, `missing provider preserves local functions`, `copies selection times`, `stale revision refreshes without losing selected screenshots`, and keyboard focus tests.
- [ ] **Step 2 — Verify red with `npm --prefix web test -- --run`.** Use API fixtures derived from actual schemas, not shapes invented only for the UI.
- [ ] **Step 3 — Implement the four screens.** Load the available design skill before actual interface authoring. Dark, Chinese-default, English locale, vertically readable task cards, at most one primary task action. Detailed methodology/raw metrics stay expandable. Poll jobs at one-second intervals only while needed. Use file picker/drop and clipboard paste; never expose MD/JSON editing, hashes, or API-key readback. Provider key input clears after save. Confirmation is wired to the future draft endpoint contract and remains disabled until a draft exists.
- [ ] **Step 4 — Verify the offline milestone.** Run component tests, `npm --prefix web run typecheck`, and `npm --prefix web run build`. Run a browser flow at 1280×720 and 1920×1080, inspect screenshots and keyboard traversal, and confirm no wide instruction table or terminal-only step appears.

**M2 gate / 里程碑验收:** A user can start locally, import/analyze, see findings, start/skip/resume an RX task and reopen the case, with no model API or Markdown editing. This is a usable independent deliverable.

---

## M3 — Screenshot-assisted review / 截图协作复核

### Task 7: Bounded multimodal gateway and explicit send consent / 受控多模态调用

**Files:** Create `workbench/ai.py`; extend settings/service/API routes; add prompt resources under `workbench/prompts/`; tests `test_ai_gateway.py`, `test_send_consent.py`.

**Consumes:** ProviderProfile/CredentialStore, registered ArtifactRefs, OperatorTaskView, SendConsent.  
**Produces:** `ModelGateway.test_connection(profile_id: UUID) -> CapabilityResult`, `extract(request: ExtractionRequest, consent: SendConsent) -> ExtractionEnvelope`, `interpret(request: InterpretationRequest, consent: SendConsent) -> InterpretationDraft`; HTTP calls use an injectable httpx transport.

- [ ] **Step 1 — Write network-boundary tests with a fake transport.** `test_no_request_without_matching_consent`, `test_changed_hash_requires_new_consent`, `test_payload_excludes_audio_absolute_paths_and_other_case`, `test_independent_extraction_hides_engine_answer`, `test_prompt_injection_cannot_request_commands`, `test_auth_rate_limit_timeout_errors_visible`, `test_text_only_model_cannot_fake_image_result`, `test_invalid_json_has_one_repair_attempt_max`, `test_unknown_artifact_or_region_rejected`.
- [ ] **Step 2 — Verify red.** Run `python -m unittest tests.workbench.test_ai_gateway tests.workbench.test_send_consent -v`; all requests stay in the fake transport.
- [ ] **Step 3 — Implement one OpenAI-compatible adapter.** Sixty-second timeout, no automatic retry of auth/network/rate-limit failures, at most one format-only repair. Build image payloads only from approved artifact derivatives; preserve originals, strip metadata on outgoing derivatives, and log exact transmitted hashes/purpose/provider/model/prompt revision without keys. Treat screenshot text as untrusted data. Connection/capability tests are explicit actions, using synthetic content. Do not let an LLM choose an endpoint, execute a tool or access a file.
- [ ] **Step 4 — Verify offline fallback and capability messaging.** UI continues showing local analysis and saved material when the provider is unavailable. The send preview names precisely the selected material and purpose; a changed material set invalidates approval. No real provider call is required to mark these tests passing.

**Deliverable:** Model access is a controlled application service, not a hidden side effect of importing audio.

### Task 8: Screenshot draft extraction, one-action confirmation and idempotent evidence / 截图草稿与确认入库

**Files:** Extend `workbench/service.py`, `workflow.py`, `api.py`; create `web/src/review/MaterialIntake.tsx`, `ExtractionReview.tsx`; backend tests `test_review_submission.py`, frontend draft tests and versioned measurement JSON fixture.

**Consumes:** ExtractionEnvelope, ArtifactRefs, TaskSpec, CaseStore mutation semantics.  
**Produces:** Builds on Task 4's `CaseService.attach_material`; adds `request_extraction(task_id, context: MutationContext, artifact_ids: list[UUID], consent: SendConsent) -> JobRef` and `confirm_draft(task_id, command: ConfirmDraft) -> CaseSnapshot`; no direct model-to-evidence write path.

- [ ] **Step 1 — Write real-service tests.** `test_draft_is_not_evidence_before_confirmation`, `test_batch_accept_creates_traceable_evidence`, `test_unknown_does_not_equal_no_anomaly`, `test_wrong_file_channel_or_selection_is_flagged`, `test_duplicate_confirm_adds_once`, `test_stale_draft_cannot_overwrite_new_head`, `test_user_correction_preserves_original_model_draft`, `test_model_and_tool_versions_are_recorded`, `test_measurement_json_import_uses_same_confirmation_path`.
- [ ] **Step 2 — Verify red and UI behavior.** Use generated PNG/JPEG fixtures and fake extraction responses. The user sees source regions and a single “save this observation” action, with optional unknown/correction controls; no default per-field questionnaire.
- [ ] **Step 3 — Implement candidate-to-evidence conversion.** Accept only registered artifacts and a draft still bound to the current task/spec. Validate scope, units, finite numeric values, source regions and method before storing; reading uncertainty never disappears on confirmation. JSON export import format is `akiforensics.measurements.v1`, containing task scope, tool version/settings, observations and attachment IDs; malformed/unknown formats are rejected with guidance. Evidence and new assessment head commit together with the mutation receipt.
- [ ] **Step 4 — Verify the end-to-end interaction.** Run targeted backend/UI tests; confirm a blurry screenshot leads to unknowns and optional re-capture rather than a guessed cutoff. New screenshot artifacts or task revisions invalidate stale confirmations. Existing engine values and older evidence remain byte-for-byte unchanged.

**Deliverable:** The user contributes screenshots/files and confirms a draft, while the program handles all field mapping and provenance.

### Task 9: Versioned assessment and fixed-snapshot export / 版本化解释与导出

**Files:** Extend workflow/service; create `workbench/exports.py`; update case UI to show evidence history, comparisons/gaps; tests `test_assessment.py`, `test_exports.py`, related UI tests.

**Consumes:** Confirmed EvidenceRecords, ScopedMeasurement, ComparisonResults, AnalysisRun and explicit case revision.  
**Produces:** `WorkflowService.assess(snapshot: CaseSnapshot) -> InvestigationAssessment`, `ExportService.build(case_id: UUID, revision: int) -> ExportRef`; manifest includes snapshot SHA, version axes, evidence/artifact hashes and generated files.

- [ ] **Step 1 — Write snapshot/comparison tests.** `test_scope_mismatch_is_not_comparable`, `test_image_agreement_is_indicative_not_origin_proof`, `test_conflict_creates_gap_without_overwriting_measurement`, `test_model_cannot_cite_unknown_evidence`, `test_assessment_revisions_preserve_history`, `test_export_uses_requested_revision_even_if_head_advances`, `test_export_failure_keeps_previous_manifest`, `test_reopened_store_exports_existing_plots_and_human_evidence`.
- [ ] **Step 2 — Verify red.** Render from a reopened real temporary store, not a manually simplified dict; assert actual exported content/hash manifests, not just counter increments.
- [ ] **Step 3 — Implement assessment and export.** Deterministic rules set `unreviewed/consistent/conflicting/insufficient`; validated AI explanation may enrich narrative with citations/alternatives but cannot reclassify raw observations or provide calibrated origin probability. Export bilingual HTML + JSON from one immutable snapshot, using persisted plot artifacts and explicit human-evidence sections. Load the design skill before changing export HTML layout. Escape all file/model/user text. Stage the whole export and publish a complete manifest last; do not silently mark an older export current.
- [ ] **Step 4 — Verify pass and honest completion.** A user can finish with unresolved questions or skipped steps; the UI/export state this plainly. Independent-review material stays separated. Reopening the case preserves selected segments, evidence and exported figures without re-running the signal analysis.

**M3 gate:** Full import → analysis → one RX step → screenshot extraction → confirmation → comparisons/context → saved result/export works with a mocked provider. Mark this as integration validation, not a successful real vision/RX test.

---

## M4 — Acceptance and delivery / 验收与交付

### Task 10: Browser acceptance, crash paths and manual verification / 整体验收

**Files:** Add `web/e2e/workbench.spec.ts`, `tests/workbench/test_end_to_end.py`, Playwright config; update `run_acceptance.py` only for portable workbench fixtures/source labels; add `docs/WORKBENCH_ACCEPTANCE.md`.

**Consumes:** All earlier task interfaces and a fresh temporary data root; fake provider, generated audio/screenshots, and an optional explicitly supplied real audio path.  
**Produces:** Reproducible automated acceptance and a separate manual acceptance checklist with explicit source/verification levels.

- [ ] **Step 1 — Write whole-path failure and recovery tests.** `import → job → reload → RX step → paste → consent → draft → confirm → export`; duplicate clicks; stale second tab; server stop during analysis; image from a different task; unsupported vision provider; invalid model JSON; failed export; independent-review leakage in both API response and rendered DOM.
- [ ] **Step 2 — Verify tests fail when a boundary is intentionally broken.** Use a temporary fault injection/fake transport, not weakened test expectations. Remove the injection afterwards. Check that source verification labels distinguish synthetic audio, real audio, mocked vision and real operator execution.
- [ ] **Step 3 — Run automated checks.** `python run_tests.py`, `npm --prefix web test -- --run`, `npm --prefix web run typecheck`, `npm --prefix web run build`, `npm --prefix web run test:e2e`. Expected: all configured suites pass; absent optional real corpus is explicitly skipped, not counted as a real-method success. No GitHub Actions or external provider calls are started.
- [ ] **Step 4 — Prepare a manual acceptance case for the owner.** Starting from the release, perform a real RX task and optional real vision request with explicit send consent, confirm observations and reopen/export. Record actual screenshot readability and user interactions. Until performed, keep this gate `PENDING-OWNER`; do not claim the full human workflow has been independently validated.

**Required UX assertions / 交互硬验收:** no terminal, MD/JSON edits, hashes, or transcription of all values; only file import, one step at a time, material intake, optional clarification and confirmation. No compulsory manual review to export an initial result.

### Task 11: Installable release, compatibility, documentation and rollback / 发布与回滚

**Files:** Update `pyproject.toml`, `config.py`, optional resource lookup in `tasks.py`, `README.md`, human/evidence docs and local Skill; create `build_support.py`, `scripts/build_release.py`, `packaging/workbench/setup.cmd`, `start.cmd`, `docs/WORKBENCH_MANUAL.md`; update release notes and archive only after validation.

**Consumes:** Built frontend, OpenAPI-generated types, validated store schema and all acceptance results.  
**Produces:** `release/AkiForensics-v0.4.0-workbench.zip` containing built static UI, installable Python package, launcher/setup scripts, license, bilingual manual, version manifest and validation notes; no user material or credentials.

- [ ] **Step 1 — Write clean-install/archive tests.** `test_wheel_default_config_outside_checkout`, `test_packaged_ui_available_without_node`, `test_legacy_cli_help_and_fixture_analysis`, `test_release_excludes_cases_keys_audio_generated_ledgers_and_nested_zips`, `test_package_defaults_match_tracked_config_hash`, `test_public_corpus_templates_are_tracked`. Use a fresh temporary install root, not the editable source import path.
- [ ] **Step 2 — Make package resources and build inputs explicit.** Keep tracked root TOMLs as canonical config sources; `build_support.py` copies them into wheel package resources during build, with checksum checks. Default resolution is explicit override → packaged resources; editable development resolves the tracked source. Build scripts stage the compiled UI as package data. A wheel without built UI must fail its release check rather than silently start a blank page.
- [ ] **Step 3 — Document and build the release.** Run frontend build, Python wheel build, then `python scripts/build_release.py` with an explicit version. Setup installs into a managed local environment; launcher uses that environment, checks Python/ffmpeg and opens loopback. Document dependencies honestly: no Node needed at runtime, Python/ffmpeg still required. Update EN-first bilingual README/manual, new workbench state/evidence rules, method limits and legacy CLI usage. Keep generated private data outside the checkout. Do not delete old builds, local cases or caches unrelated to this release without the existing user approval conditions.
- [ ] **Step 4 — Verify and present the ready files.** Install/run from an unrelated directory, repeat offline acceptance and inspect the archive manifest. Record source SHA and version axes; ensure no localhost URLs, raw keys, real sample identities or private paths leak into public docs or package fixtures. Return the release and test report for user acceptance. Commit/push/CI and cleanup remain separate user decisions.

**Rollback / 回滚:** leave workbench data intact, stop the local service, and use the baseline CLI at `bcaf906...`. No migration destroys original audio or old report files. Before any future database migration, create a verified backup and test recovery.

---

## 4. Milestone gates and execution order / 顺序与验收门

| Milestone | Tasks | Reviewable result / 可审查结果 |
|---|---|---|
| M1 | 1 → 2 → 3 | Local store + artifact provenance + recoverable analysis job |
| M2 | 4 → 5 → 6 | Offline workbench genuinely usable without API/Markdown |
| M3 | 7 → 8 → 9 | Screenshot drafts, one-action confirmation, saved comparisons/history |
| M4 | 10 → 11 | End-to-end tests + release from clean installation; manual gate remains honest |

Do shared contracts/store first. UI implementation and provider adapter can be delegated after their interfaces are stable; never let independent workers invent competing case/task/draft schemas. Perform an integration review at each milestone before broadening scope. / 公共模型与存储先稳定，再并行界面和模型适配；每个里程碑先集成验收。

## 5. Plan self-review / 计划自审

- Spec coverage: user flow → Tasks 4/6/8; persistence/history → 2/3/9; provider/privacy → 5/7; review modes → 4/6/10; comparison limits → 4/8/9; package/rollback → 11.
- Five Review Focus failures are assigned to explicit tests above. / 五类重点故障均有所属测试。
- Real model/RX verification remains separate from mocks and test-fixture generation. / 模拟测试与真人验收分列。
- The new workflow does not depend on MD parsing, a model-generated task identity, or manually copied technical values. / 主流程不依赖填表或手工技术字段。
- Thresholds and source-classification claims are not expanded. / 不借界面改造扩大检测结论。
- No commits/pushes/global registration/CI implied by task checkpoints. / 任务完成不等于授权发布。

## 6. Chinese execution guide / 中文执行说明

这部分对应上面相同编号的任务，方便按中文审阅执行逻辑；文件名、类型、接口与测试命令以上面的英文契约为准，不另建第二套实现。

1. **共用契约与依赖边界。** 先为有限数值、未知/未发现的区别、任务指纹、操作视图隔离写失败测试，再实现统一数据类型。新增工作台依赖走可选安装项；CLI 原有依赖不扩张。先修根级 `/corpus/` 忽略规则，避免文档模板再次被吞。
2. **案件与附件持久化。** SQLite 保存完整历史快照、当前 revision 和请求回执，文件按不透明 ID 归档。相同提交重复发送返回原结果；旧页面写入必须拒绝。测试要覆盖崩溃、断写、恶意文件名、伪装图片以及原音频完全不变。
3. **后台分析与恢复。** 用独立 Python 进程调用已有引擎；一次只跑一个 DSP 任务。任务开始前检查容量、时长和声道范围；取消只终止本任务及其 ffmpeg 子进程。趁运行时数组还在，保存图表和选段；重启后把未完成任务如实标为 interrupted，不假装完成，也不静默重复收费请求。
4. **单步 RX 调查。** 用户可直接导出初筛，也可针对一项发现发起复核。一个案件最多一个活跃任务，按准备、提供材料、确认观察推进，允许跳过和继续。只有同区间、同声道、同测量对象才比数字；分辨率稳定不能被写成编码器与 EQ 的来源证明。
5. **本地服务与启动。** 服务只绑定本机，使用启动令牌和同源请求检查，提供案件、任务、附件和后台进度接口。密钥进入系统凭据库；保存失败就提示，不能退回明文。未配置 API 时保留本地全部功能。新增启动命令后，验证旧 CLI 仍可运行。
6. **离线可用界面。** 四个入口为案件、发现、当前复核、设置。深色主题、默认中文、英文工具术语；任务用纵向短卡片，避免长表格。用户只需选文件、复制时间、贴图、继续；不展示让用户填写的 ID、Hash、JSON 或命令行。验证较小窗口、键盘操作与刷新恢复。
7. **模型调用与外发控制。** 首版只实现一个 OpenAI-compatible 适配器。用户看到材料预览并点击发送后，才允许发送选中的截图和必要上下文；原音频、绝对路径、其他案件材料禁止混入。测试覆盖无视觉能力、网络故障、认证失败、非法 JSON、图片提示注入和伪造引用；自动测试全用 fake transport。
8. **截图草稿与一次确认。** 提取结果先作为草稿，显示原图/区域和读数依据；清楚的内容一次确认，模糊项可标未知，禁止让用户逐字段补完整张表。确认使用数据库事务生成新证据，保留模型原草稿、人工修正和参数偏离；双击、旧草稿或错误任务都不能覆盖已有证据。
9. **版本化解释与报告。** 比对状态按 consistent、conflicting、not_comparable 记录。模型可以补充有引用的解释，但不能改原测量或把一致读数当作额外 AI 来源票数。导出必须绑定指定 revision，包含人工证据、未知项、冲突、替代解释和方法局限；中途失败保留旧报告，不能冒充最新。
10. **整体验收。** 真正用浏览器跑导入、分析、刷新、复核、截图、授权发送、草稿、确认和导出；并主动测试重启、重复点击、失效页面、模型故障和盲化数据泄漏。模拟模型只证明接口正确；真人 RX 和真实模型读图必须另记人工验收，未做就是 PENDING-OWNER。
11. **打包、文档与回滚。** 包内配置和静态 UI 必须离开源码目录仍可使用，用户不需 Node；Python/ffmpeg 的先决条件写清楚。安装包禁止包含私人曲目、案件、密钥、生成式验收记录或其他压缩包。更新双语说明后给出 `release/` 成品供用户验收；本轮及任务检查点都不授权提交、推送、CI 或删除旧产物。回滚时使用旧 CLI，新案件数据保留。

## 7. Execution handoff / 执行交接

**Recommended / 推荐:** Native execution in this session, with a fresh independent reviewer at the end and integration checks at each milestone. The case/task/draft contracts are closely coupled; one owner should keep them consistent. Delegate bounded UI/provider or mechanical work only after interfaces land.

Alternative: subagent-driven task-by-task implementation with a fresh reviewer gate per task. It offers more independent checkpoints at higher context cost. Both approaches use this same spec/plan and require explicit implementation approval.

Review these documents before selecting an execution method. / 请先审阅设计和计划，再选择执行方式；本轮只交付文档。
