# AkiForensics Local Workbench — MVP Design / 本地工作台 MVP 设计

**Date / 日期:** 2026-11-28  
**Baseline / 基线:** `bcaf9069e77f647ba5f1ee3bd11b21a6f17c3762` (package 0.3.4)  
**Status / 状态:** Elaborates the user-approved conversational MVP; detailed design and implementation plan await review. Planning approval does not authorize product implementation, commits, pushes, CI, or external data transmission. / 本文细化用户已批准的产品方向；详细方案待审阅，本轮不实施、不提交、不推送、不运行 CI、不外发材料。

## 1. Purpose and success / 目的与成功标准

Build a single-user, local browser workbench around the existing Python analysis engine. The user imports an audio file, sees automatically collected findings, performs at most one visible review step at a time, pastes screenshots or imports measurement files, confirms the resulting observation draft, and resumes the investigation without editing Markdown, JSON, IDs, or hashes.

目标是减少用户操作：交音频 → 自动分析 → 必要时执行一个具体操作 → 粘贴截图/导入软件数据 → 确认识别结果 → 继续调查。任务身份、字段格式、证据归档和版本关联全部由程序负责。

Success means this entire path works from the local release, survives a browser/backend restart, preserves original measurements, and exports the same revision shown in the workbench. It does not mean the current DSP heuristics have become a validated AI-origin classifier.

验收针对真实使用闭环、恢复能力和证据可追溯性；不能把界面验收或合成测试通过等同于 AI 鉴别准确率验证。

## 2. Approved scope / 已批准范围

- Local browser UI; React + TypeScript frontend and Python + FastAPI backend. / 本地浏览器界面与 Python 服务。
- Existing user-configured model API, with text and image support behind one provider adapter. / 使用用户配置的现有模型 API。
- Local automatic analysis; optional RX spectral review; screenshot/file intake; extraction drafts; human confirmation; comparisons; saved investigations; exports. / 首版打通自动分析与 RX 截图复核。
- Default investigation mode; a separate independent-review projection hides analyst results. / 默认调查模式，独立复核使用单独的操作视图。
- Existing CLI remains available. / 保留原 CLI。

### Non-goals / 非目标

No RX GUI automation, UVR execution/stem analysis, Pure Analyzer adapter, new detector, model training, detector calibration, online music lookup, raw-audio uploads to model APIs, general agent shell, multi-user accounts, remote hosting, native desktop shell, installer EXE, or batch-review UI. Existing related CLI functionality is retained but is not promoted into the MVP.

首版不做软件自动控制、新检测器或完整 Agent 平台；UVR/Pure Analyzer 留作后续适配器。MD 操作单保留为旧 CLI 的兼容输出，退出工作台主流程。

## 3. Product flow / 产品流程

### A. First run / 初次启动

A Windows launcher checks Python and ffmpeg/ffprobe, starts one loopback service, and opens its local URL. Node is needed only to develop/build the UI. Missing prerequisites produce actionable instructions rather than a traceback. The workbench can run local analysis before any model key is configured.

用户启动后即可导入音频；API 设置可以稍后完成。开发环境需要 Node，用户运行已构建的工作台不需要 Node。

### B. Import and automatic analysis / 导入与自动分析

A file picker/drop area imports one file into a managed case directory, computes its SHA-256 while copying, and preserves that copy read-only by application convention. The supplied original is never modified. The user sees real stages—import, probe, decode, measurements, plots, saved—not fabricated percentages. A background job continues when the page is closed.

导入时自动归档原件副本、计算 Hash。长任务在后台执行，关闭网页不丢结果。缺失解码器、损坏文件或不支持的输入保留案件与失败原因，允许重试。

### C. Findings and optional next step / 发现与可选下一步

The case page shows measured facts, the legacy preliminary assessment with its limitations, standing alternative explanations, and current gaps. It offers one review action when a finding needs confirmation, is unreliable, or the user requests an independent check. A stable automatic measurement does not automatically require the user to repeat it in RX.

自动测量完成后，用户可直接导出当前阶段结果，也可针对某项发现点“复核”。默认不强制每首歌跑人工任务，不把“没有复核”伪装为“已验证”。

### D. One RX review task / 单个 RX 复核任务

The first template is `rx_spectral`, with three short steps:

1. **Prepare / 准备:** display the managed audio location, selection times in seconds and `mm:ss.mmm`, and the approved RX settings. One-click copy avoids retyping. No guessed menu names; version-specific help is a maintained tool profile.
2. **Capture / 提供材料:** paste/drop screenshots or import the documented measurement JSON format. Up to four screenshots are linked to this task. No field-by-field transcription.
3. **Confirm / 确认观察:** show extracted facts next to their source image/region. One confirmation accepts the legible draft. Unreadable values remain unknown; only unresolved items offer a small clarification control. Saving does not require invented values.

界面一次只显示当前一步。步骤有“稍后继续”“无法完成”出口；用户可直接结束并导出证据不足的结果。图片中的数字、声道、区间、FFT 和软件版本尽量自动读取。

### E. Continued investigation / 继续调查

Confirmed observations append evidence. The comparison layer reports consistent, conflicting, or not-comparable results with an explicit measurement basis. The assessment records new context and remaining questions; it never rewrites engine measurements or retroactively changes an older assessment. The user can finish at any point. After three submitted/skipped review tasks in one case, further review requires an explicit “continue investigation” action; the AI cannot create an unbounded task loop.

人工结果是新增证据。结论可以有新版本，旧结论与原测量继续可查；截图一致也不能自动升级成 AI 来源的可靠证明。

## 4. UX requirements / 交互要求

- Four routes: case list/import, case overview, active review, provider settings. / 四个入口：案件、发现、当前复核、设置。
- Dark theme; Simplified Chinese default with English tool/menu terms; English locale available. Documents and README are bilingual, English first. / 深色主题，中英界面文案集中管理。
- Main content is a vertically arranged workspace, not a wide multi-column instruction table. Primary task instructions stay short; methodology and raw values are expandable. / 禁止重现长表格挤压步骤。
- The main path never asks for a card hash, task ID, JSON field, Markdown edit, or command line. / 技术身份不进入普通用户流。
- Screenshot confirmation supports one batch action; unknowns are optional exceptions. / 一次确认整批清楚的信息，只处理读不清的项。
- No general chat panel in the MVP. AI guidance appears beside the current finding or step. / 首版围绕任务提供 AI 协助，避免聊天记录成为状态存储。
- Keyboard/file-picker alternatives to drag/drop; readable at 1280×720 and 1920×1080, keyboard focus visible. / 验证较小窗口与键盘操作。

## 5. Architecture and ownership / 组件职责

```text
React UI
  └─ same-origin HTTP commands + job polling
       └─ FastAPI + application services
            ├─ SQLite case snapshots, jobs and mutation receipts
            ├─ managed artifact files and revision-specific exports
            ├─ one managed Python analysis worker at a time
            │    └─ existing decode / metadata / spectral / beatgrid / verdict
            └─ bounded model gateway
                 └─ user-selected text/images only, explicit send consent
```

The browser is a client, the service owns state, DSP owns numeric measurements, and model outputs are untrusted drafts. API responses expose typed persisted data, never raw PCM arrays or arbitrary local paths. Automatic analysis, task progression, and evidence confirmation use the same services regardless of UI entry point.

浏览器只负责展示与操作；程序管理流程；Python 做测量；模型做解释和候选提取。用户刷新页面或换模型都不能丢失案件状态。

### Technology decisions / 技术选择

- Backend: Python ≥3.11, FastAPI/Pydantic 2, uvicorn, httpx, stdlib SQLite, Pillow, OS keyring; workbench dependencies are an optional Python extra.
- Frontend: React 19, TypeScript 5, Vite 7, Node ≥22.12 for development; npm lockfile; native fetch and React state, no general chat framework or workflow framework.
- Tests: existing unittest runner plus workbench unittest/TestClient tests; Vitest + Testing Library for components; Playwright for browser acceptance.
- One loopback backend serves the built UI and API at the same origin. One DSP worker at a time; no Redis/Celery, cloud database, or separate always-running Node server.

这些版本是实施目标，依赖的具体补丁版本在实施时验证后锁定；本轮未安装依赖。

## 6. Persistent data model / 持久化数据模型

The following are typed Pydantic models in `workbench/models.py`; IDs are opaque UUIDs generated by the service.

| Model | Required contents / 必需内容 |
|---|---|
| `SourceAsset` | ID, SHA-256, byte count, display name, managed artifact ID, format/rate/channels/layout/duration |
| `ArtifactRef` | ID, case ID, SHA-256, media type, byte count, kind, optional parent artifact ID; filesystem path stays server-internal |
| `MeasurementScope` | Source asset ID, start/end sample (end exclusive), sample rate, channel selector, algorithm/version, FFT/window where applicable |
| `AnalysisRun` | Run/job IDs, source/config hashes, software/threshold versions, compact metrics, legacy assessment, plot artifact IDs, candidate review scopes |
| `ReviewTask` | Unique task ID, case ID, round, immutable specification/hash, current step/status; legacy task kinds are not user-entered identifiers |
| `ObservationDraft` | Draft/task IDs, source artifact IDs, candidate values/settings/scopes, reading method, source regions, unresolved items, model/prompt version; no confirmed evidence yet |
| `EvidenceRecord` | Immutable evidence ID, task/source/artifact references, confirmed values or explicit unknowns, reading method, confirming action/time, deviations, optional superseded evidence ID |
| `ComparisonResult` | Engine and human evidence references/scopes, result, comparison strength, reason, documented tolerance or not-comparable reason |
| `InvestigationAssessment` | Versioned status, explanation, cited evidence IDs, alternatives, gaps, optional next template; legacy source hypothesis remains separately visible and preliminary |
| `CaseSnapshot` | Case ID, integer revision, schema/mode/status, all persisted references, analysis/assessment heads, active task ID; no PCM or `_plotdata` |

`reading_method` is one of `software_export`, `screen_display`, `graph_estimate`, or `user_note`. Numeric values must be finite; unreadable is null with a reason. A reported absence of a boundary differs from an unreadable image. Model self-reported confidence is not a calibrated probability.

截图估读、软件直接导出和人工听感分开标识。所有采纳的观察都能追溯到原图、区域、参数和确认动作。附件 Hash 能证明存储的截图没有变化，不能独立证明截图展示的就是目标音频；文件关联、声道和选区还需要界面信息与执行记录核对，无法核对时保留不确定性。

### Store and files / 数据库与文件

SQLite tables: `cases`, `case_revisions`, `artifacts`, `jobs`, `mutation_receipts`, `provider_profiles`. Each snapshot is append-only JSON in `case_revisions`; `cases.head_revision` is a transactional pointer. Job state is stored separately. No ORM, graph engine, or event-bus subsystem is needed.

Data root: `%LOCALAPPDATA%\AkiForensics\workbench\` by default, overridable with `--data-dir`. Files live in `cases/<case_id>/artifacts/<artifact_id>.<ext>` and `cases/<case_id>/exports/r<revision>/`. Partial files are staged under a managed temporary directory and atomically renamed before database references are committed. Failed writes never mutate original files or publish incomplete exports.

Private data and credentials never live in the repository or `release/`. Correct the ignore rule to `/corpus/` so that versioned documentation under `docs/corpus/` can be tracked.

### Concurrency / 并发

Every state-changing command includes `expected_revision` and a UUID `request_id`. Stale writes return 409 with the current revision. A repeated request ID with identical content returns its original receipt; reuse with different content returns 409. Receipt lookup precedes stale-revision checking, and request fingerprints are calculated from client commands before server-generated IDs/timestamps. Background job completion reloads the latest head and updates only its owned fields, provided its analysis/task is still current. Superseded jobs cannot overwrite newer evidence.

用户双击提交、刷新后重试或旧页面提交，都不能制造重复证据或覆盖新状态。

## 7. Deterministic engine boundary / 自动分析边界

Use `engine.analyze_single(..., generate_task_cards=False)` in an isolated worker. Before dropping runtime arrays, persist plots through `report.render_plots` and persist candidate review segments. Preserve measurements and config versions; sanitize non-finite values explicitly. Do not regenerate task segments from JSON that has lost `_plotdata`.

For RX comparison, rerun the existing spectral measurement on the task's exact interval and native channel after the scope is known. This reuses an algorithm, not a new detector. Only comparable scope/method pairs receive a numeric comparison; screenshot estimates remain indicative, and unknown FFT/selection/channel produces `not_comparable`. Mono downmix versus one-channel readings must not receive an authoritative agreement label.

时序阈值、AI 来源标签和校准策略本轮不调整。现有 heuristics 继续标注 preliminary；新工作台不声称能确认某个生成器或提供经过校准的 AI 概率。

### Worker lifecycle / 工作进程

Persist job states `queued/running/succeeded/failed/interrupted/cancelled`. Run one DSP worker process with a registered process tree, so cancellation terminates only that job and its ffmpeg children. On backend restart, formerly running jobs become interrupted; offer explicit retry instead of assuming completion or silently re-running provider requests. Worker manifests and partial blobs are never presented as finished results.

## 8. Workflow and evidence policy / 流程与证据规则

Case status: `imported → analyzing → ready → reviewing → ready|complete`; failures are recoverable job outcomes, not loss of the case.

RX task status: `offered → preparing → awaiting_material → extracting → needs_confirmation → submitted`. `skipped` and `inconclusive` are legal outcomes. Only one task is active per case. Review is offered by deterministic gap rules; an AI recommendation must reference a known finding, a supported template, and a reason. Unrecognized task names or tool calls are rejected.

Independent-review mode sends an operator projection to the UI and extraction model. It omits engine values, legacy assessment, analyst images, and expected frequencies. Tool names and selected intervals can still disclose context, so the product promises measurement/result isolation, not an experimentally established double-blind procedure.

Automatic measurements, screenshot observations, and model interpretations are not three independent confirmations of origin. Matching observations can verify a measurement; they do not add another independent vote that the track is AI-generated.

For the MVP, `InvestigationAssessment.status` is `unreviewed`, `consistent`, `conflicting`, or `insufficient`. It changes with confirmed evidence in a new case revision. The original engine assessment is immutable. AI narratives and proposed hypotheses are versioned interpretations with evidence citations, never replacements for observed values.

## 9. Model API boundary / 模型 API 边界

One initial provider adapter supports OpenAI-compatible Chat Completions with text and image inputs. Persist base URL and model ID locally; keep API keys in the OS credential store. The browser never receives a saved key, and keyring failure blocks saving rather than falling back to plaintext. A connection test is an explicit user action.

模型调用只在用户点击相应按钮后发生。发送前显示材料清单：选中的截图、操作参数和必要的结构化摘要；禁止默认发送原音频、文件绝对路径、整份案件或其他任务材料。

Each request is bound to a case/task/revision, selected artifact hashes, allowed purpose (`extraction` or `interpretation`), provider profile, and consent receipt. The extraction prompt does not include the expected engine answer. An interpretation request may use confirmed observations and explicitly selected measurement summaries. The gateway performs no arbitrary shell execution, file access, web lookup, or model-proposed tool invocation.

Model output is validated with strict schemas. A source region must lie in `[0,1]` image coordinates and reference an artifact in this request. Unknown settings stay unknown. Invalid JSON gets at most one constrained format-repair attempt; auth/network/rate-limit errors remain visible and require retry. A provider without image capability produces an actionable message instead of fabricated extraction.

Limits: provider call timeout 60 seconds, at most four selected screenshots per extraction. A new or changed artifact set requires new send consent. No live provider request is part of automated testing.

## 10. Local API contract / 本地 API

All `/api` requests use the launcher-created local session token. UI assets are served at the same origin. Mutations use `request_id` and `expected_revision` except first import.

| Method and path | Input → output |
|---|---|
| `POST /api/cases` | multipart audio + request ID + mode → `CaseSnapshot` |
| `GET /api/cases` | → case summaries |
| `GET /api/cases/{case_id}` | → current `CaseSnapshot` |
| `GET /api/cases/{case_id}/revisions/{revision}` | → immutable snapshot |
| `POST /api/cases/{case_id}/analysis` | mutation context → `JobRef` |
| `GET /api/jobs/{job_id}` | → persistent job state/stage/error |
| `POST /api/jobs/{job_id}/cancel` | request ID → cancelled or already-completed result |
| `POST /api/cases/{case_id}/review-tasks` | mutation context + finding ID + `rx_spectral` → `ReviewTask` |
| `GET /api/tasks/{task_id}/operator` | → sanitized `OperatorTaskView` |
| `POST /api/tasks/{task_id}/advance` | mutation context + step + action → snapshot/task state |
| `POST /api/tasks/{task_id}/artifacts` | multipart file + mutation context → artifact reference + new revision |
| `POST /api/tasks/{task_id}/extractions` | mutation context + artifact IDs + send consent → `JobRef` |
| `POST /api/tasks/{task_id}/confirm` | mutation context + draft ID + accepted/unknown decisions + optional corrections/deviations → new snapshot |
| `POST /api/cases/{case_id}/exports` | mutation context + requested revision → `JobRef` |
| `GET /api/artifacts/{artifact_id}/content` | → registered local content only |
| `GET /api/exports/{export_id}/download` | → completed revision-specific export |
| `GET/PUT /api/settings/provider` | profile metadata / key-write input → metadata-only response |
| `POST /api/settings/provider/test` | explicit request → capability/error response |

Use polling every 1 second while a job runs, stopping when the tab is hidden or the job finishes; resume by querying persisted job state. Do not claim resumable streaming/file uploads in this MVP.

Uploads: audio ≤512 MiB and ≤600 seconds, mono/stereo only in the workbench; screenshots PNG/JPEG ≤20 MiB and ≤25 megapixels. Out-of-scope inputs receive a clear error; legacy CLI support is unchanged. Verify content by probing/decoding, not the extension. A documented measurement JSON import uses the same draft/confirmation path; no arbitrary CSV or OCR-only parser is promised.

Bind only to `127.0.0.1`; validate Host/Origin, use a launcher-generated 256-bit session token, require it for sensitive reads and mutations, and never expose a token or key in logs. Uploaded files are data and are never executed. The model gateway accepts endpoint settings only from the user-owned provider profile.

## 11. Reports and provenance / 报告与溯源

Export a fixed `CaseSnapshot`: a self-contained bilingual dark HTML report and a machine-readable JSON file, with a manifest containing snapshot/version/artifact hashes. Include measurements, confirmed screenshot observations, unknowns, conflicts, model interpretations, alternatives, skipped steps, and calibration limits. Scope and reading method must be visible in evidence details. Original audio and API credentials are never included. The download endpoint accepts `format=html|json|bundle`; the bundle contains only this revision's report/data/manifest and explicitly selected report images.

Write all export files in staging, verify them, and publish a manifest last. A failed export leaves older exports available and does not label them current. The UI reads case data from the service, not from regenerated HTML. Export never silently advances to a different revision.

## 12. Migration, release and rollback / 迁移、发布与回滚

- Keep existing `analyze`, `calibrate`, `merge-submission` contracts. Add `akiforensics workbench` and `python -m akiforensics.workbench` as new entry points.
- New workbench cases start in a new local store; do not auto-import old reports or scan private directories. / 不自动迁移旧文件或扫描私人曲库。
- Make default configuration available as package resources; the tracked root configuration is the source, build output copies are generated and hash-checked. Explicit config overrides remain supported.
- Source UI in `web/`; built static assets are generated package data. Development Node deps/caches, local stores, keys, case exports, and generated acceptance ledgers must be ignored.
- Delivery target is a new `0.4.0` workbench release, after approval and actual validation. Ship a built UI, Python package, Windows setup/start scripts, bilingual README/manual, license, and versioned notes. Python and system ffmpeg remain prerequisites; no claim of a standalone EXE.
- Rollback is returning to the baseline CLI and leaving the new case data untouched. Schema migrations back up the database before changes; no destructive migration or cleanup of unrelated files.
- No global Skill registration, CI, repository publication, commits, or pushes as part of this planning task. / 本轮仅文档。

## 13. Acceptance gates / 验收门

1. **Local/offline:** fresh launch, import supported audio, see background stages/findings, close/reopen, and export without a model key.
2. **RX interaction:** complete a single RX review using only guided steps, screenshots/file import and confirmations; no Markdown/JSON editing or command line.
3. **Draft integrity:** blurry/wrong-setting images produce unknowns or actionable questions, not invented facts; source scopes and screenshots remain traceable.
4. **Privacy:** no external request before consent; requests contain only approved assets/context; keys never appear in exports, logs or API responses.
5. **State:** duplicate submission is idempotent, stale tabs are rejected, interrupted jobs recover honestly, original measurements remain unchanged.
6. **Review isolation:** operator API/view and extraction context omit analyst answers; indirect-context limits are disclosed.
7. **Comparison:** scope mismatch is not-comparable; valid screenshot comparisons stay indicative; no confidence inflation or calibrated probability claim.
8. **Export/release:** UI and exports agree on a fixed revision; installed release works outside the checkout without Node; build artifacts contain no user material or credentials.
9. **Validation honesty:** mocked-provider tests verify integration, not vision accuracy. One opt-in live model/RX run remains a manual acceptance item until actually performed.

## 14. Delivery milestones / 交付里程碑

- **M1 — Local foundation / 本地基础:** contracts, durable store, artifacts, background engine execution.
- **M2 — Usable offline workbench / 可用离线工作台:** local API/launcher, case UI, deterministic one-step RX workflow.
- **M3 — Screenshot-assisted review / 截图协作:** provider settings/gateway, extraction drafts, confirmation, comparisons and versioned assessments.
- **M4 — Acceptance and release / 验收与发布:** failure-path browser tests, packaging, migration docs, clean-install checks, optional real-provider/RX acceptance.

Implementation tasks and exact interfaces are defined in the accompanying implementation plan. / 逐任务文件、接口与测试见配套实施计划。
