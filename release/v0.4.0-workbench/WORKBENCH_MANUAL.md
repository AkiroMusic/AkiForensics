# AkiForensics Workbench Manual / 本地工作台手册

Local, single-user investigation workbench around the existing analysis
engine. / 围绕现有分析引擎的本地单人调查工作台。

## Start / 启动

1. `scripts\setup.cmd` once (creates `.venv`, installs the `workbench` extra). / 首次运行安装环境。
2. `scripts\start.cmd` — opens `http://127.0.0.1:<port>/#session=…` in your browser. The random session token in the URL is required; share neither it nor the URL. / 启动并打开本地页面；URL 中的会话令牌不要外传。
3. Requires Python ≥3.11 and `ffmpeg`/`ffprobe` on PATH. Node is only needed to build the UI. / 运行需要 Python 与 ffmpeg；Node 仅开发期需要。

## Flow / 使用流程

1. **Import 导入** — choose audio; the workbench keeps a managed copy and its SHA-256. The original is never modified. Mono/stereo only, ≤512 MiB, ≤600 s. / 原件不改，仅复制归档。
2. **Analysis 自动分析** — background job with honest stages (读取/解码/测量/图表/选段). Closing the page does not lose results; failed jobs stay visible with a retry. / 后台执行，刷新不丢。
3. **Findings 发现** — measured legs, the preliminary assessment with alternatives, and one optional next review. A clean automatic result does not force a manual repeat. / 不强制每首人工复核。
4. **Review 复核** — one step at a time: copy the managed file location and interval, follow the RX settings, attach screenshots or a measurement JSON (`akiforensics.measurements.v1`), then let the model transcribe a draft. / 一次一步。
5. **Confirm 确认** — review the extracted table; clear rows are accepted in one action, unclear ones can be marked unknown. Nothing is written as evidence until you confirm. / 草稿确认后才入库。
6. **Evidence 证据** — comparisons are shown with their basis: mono-downmix versus single-channel readings are `not_comparable`; screen estimates are indicative, never authoritative. / 不同测量对象不硬比。
7. **Export 导出** — HTML + JSON + manifest bound to one immutable case revision. / 固定快照导出。

## Privacy / 隐私

- Everything runs on `127.0.0.1`; the API requires the launch token and checks Host/Origin. / 仅本机。
- Model calls happen only after an explicit material preview and consent; only selected screenshots (metadata-stripped copies) and the task context are sent. Original audio, absolute paths and credentials never leave. / 发送前预览，只发选定材料。
- API keys live in the OS credential store; none are written to SQLite, exports or logs. / 密钥进系统凭据库。

## Limits / 边界

- Verdicts remain evidence-weighted hypotheses; thresholds are unchanged from
  the CLI engine. The workbench does not produce a calibrated AI probability. / 不产生校准过的 AI 概率。
- Independent review hides analyst results from the operator view, but tool
  names and intervals can still reveal context: this is measurement/result
  isolation, not a proven double-blind procedure. / 不是严格双盲。
- No RX GUI automation, no UVR/Pure Analyzer execution in this version. / 不做软件自动控制。
- Case data lives under `%LOCALAPPDATA%\AkiForensics\workbench\` (override
  with `--data-dir`). Back up that directory to keep investigations. / 案件在本机数据目录。

## Recovery / 故障

- Restart: reopen the app; interrupted analysis jobs are marked `interrupted`
  and can be retried. / 重启后如实恢复。
- Stale page: mutations return 409 and the UI refreshes; no silent overwrite. / 旧页面不覆盖新状态。
- Missing model key or vision capability: local analysis, material intake and
  export keep working; extraction reports an actionable error. / 模型不可用不影响本地分析。
