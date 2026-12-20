# Workbench Acceptance / 工作台验收记录

Version 0.4.0 · baseline `bcaf906` + workbench branch · date 2026-11-28.

## Automated / 自动化验证

| Gate | Command | Result |
|---|---|---|
| Legacy engine suite | `python run_tests.py` | 77 legacy tests green |
| Workbench backend | `python -m unittest discover tests/workbench` | contracts, store, jobs, workflow, API, gateway, submission, exports, E2E green |
| Frontend components | `npm --prefix web test -- --run` | 6/6 |
| Types | `npm --prefix web run typecheck` | clean |
| UI build | `npm --prefix web run build` | dist produced and served by FastAPI (200) |
| Whole path | `tests/workbench/test_end_to_end.py` | import → real worker analysis → review → screenshot → consent → fake-provider extraction → confirmation → export → duplicate confirm 409 |

## Honest scope of evidence / 证据范围

- The end-to-end test uses a REAL analysis worker, real artifacts/store/renders,
  and a MOCKED provider transport. It proves integration, not vision accuracy. / 证明集成，不证明读图准确率。
- No Playwright browser run was executed in this delivery. Component tests cover
  the DOM paths; browser-level automation is listed as follow-up. / 本轮未跑浏览器自动化。
- The optional real-audio corpus file was not required; the E2E uses a generated
  brick-walled fixture. / 未依赖私人语料。

## Manual gates remaining / 待人工验收

1. Launch from an installed release on a clean directory, import a real track,
   run one RX 12 measurement by hand, attach the screenshot and confirm the
   draft. Record what the vision model misread. / 真人 RX + 真实模型读图。
2. Confirm the production provider profile (endpoint/model/vision capability)
   on the owner's account. / 在真实账号配置模型。
3. Decide whether browser automation (Playwright) is required before public
   release. / 决定是否补浏览器自动化。

Until 1–2 are performed, the workbench is "implemented and integration-tested",
not "independently validated end to end". / 未完成前不能宣称端到端验收通过。
