# AkiForensics v0.4.0 — Local Investigation Workbench

First workbench release. The legacy CLI (`analyze`, `calibrate`,
`merge-submission`) is unchanged; the workbench is an optional extra.

## What ships

- **Local browser workbench** (React + FastAPI, loopback only): case import
  with managed copies and SHA-256, background analysis with honest stages,
  one-at-a-time RX review, screenshot/measurement intake, model-written
  observation drafts, one-action confirmation, evidence and comparison history,
  revision-bound HTML/JSON/manifest exports.
- **Evidence model**: drafts are never evidence until confirmed; unknown stays
  unknown; mono-downmix vs single-channel readings are `not_comparable`; screen
  estimates stay indicative. Engine measurements are never rewritten.
- **Model boundary**: one OpenAI-compatible adapter, explicit material preview
  + consent, metadata-stripped screenshot copies, strict JSON schemas, one
  format repair at most, no tools/endpoints chosen by the model. Keys live in
  the OS credential store.
- **Durability**: SQLite case revisions with idempotent mutation receipts and
  stale-write rejection; one owned DSP worker with process-tree cancellation;
  interrupted jobs recover honestly.
- **Distinct review mode**: operator projection hides analyst results (measurement
  isolation, not a proven double-blind procedure).
- **Packaging**: wheel-safe packaged config + built UI, `scripts/setup.cmd`,
  `scripts/start.cmd`, bilingual README/manual, version manifest in the release
  archive.

## Tests

77 legacy tests + workbench suites (contracts, store, jobs, workflow, API,
gateway, submission, exports, end-to-end) + 6 frontend component tests + typecheck
+ production build. The end-to-end test uses a real worker and a mocked provider
transport: integration proven, vision accuracy not claimed.

## Not included

RX GUI automation, UVR/Pure Analyzer execution, ML detectors, calibrated AI
probability, browser automation (Playwright), multichannel DSP. See
`docs/WORKBENCH_ACCEPTANCE.md` for the remaining manual gates.

## Upgrade / rollback

Install over the previous version; case data lives outside the repo and is
never deleted by the build. Roll back by returning to the CLI at the previous
commit/tag; workbench data remains readable but unused.
