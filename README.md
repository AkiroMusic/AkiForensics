# AkiForensics

**Forensic toolkit for detecting AI-generated music (Suno-style) from the audio file itself** — three automated evidence legs, graded verdicts, bilingual HTML reports, and a human-in-the-loop task-card protocol (iZotope RX 12 / UVR5 / Pure Analyzer) for evidence the engine can't reach.

**AI 生成音乐取证工具** —— 三条自动化证据链（节拍网格时序 / 有损截止指纹 / 元数据链）、分级判定、双语 HTML 报告，外加人工在环任务卡协议（iZotope RX 12 / UVR5 / Pure Analyzer）：AI 发卡 → 真人执行 → 回传数值与截图 → AI 双轨合并。

> **Honesty note** · Thresholds (version in `config/thresholds.toml`) are calibrated on one confirmed case + a small real-AI reference set; the human side is physics-based. Verdicts are evidence-weighted, not ground truth. Run `calibrate` against a human/AI reference corpus before relying on binary calls.
>
> **诚实声明** · 阈值（版本见 `config/thresholds.toml`）基于单一确认案例 + 小规模真实 AI 参考集；人类侧为物理先验。判定为证据加权结论，非 ground truth。在用 `calibrate` 跑过参考语料之前，不要把二值结论当真值用。

## How it works · 工作原理

Three analytical modules, grouped into evidence families (timing is audio-intrinsic; spectral + metadata form the correlated delivery-chain family and are fused as one vote), graded and converged:

三个分析模块按证据族分组（时序为音频内在证据；频谱 + 元数据构成相关交付链族并合票），逐条分级后收敛：

| Leg | What it measures | Discriminative power |
|---|---|---|
| **A · Beat-grid timing** 时序 | Kick onsets vs best-fit constant-BPM grid; sub-ms residuals via cross-correlation. Quantized DAW render ⇒ residual std < 0.2–0.6 ms, ~100% within ±0.3 ms, round BPM. Observed on real Suno corpus (n=7): std 1.3–3.4 ms, non-integer tempo — an empirical range, not a universal law. | **Decisive** (audio-intrinsic) |
| **B · Spectral fingerprint** 频谱 | Brick-wall cutoff + HF band variability inside a nominally lossless container ⇒ lossy-source fingerprint (e.g. LAME 320's 20.5 kHz wall; observed Suno originals cluster at ~20.1 kHz, n=7). | Delivery-chain evidence |
| **C · Metadata chain** 元数据 | FLAC block inventory, STREAMINFO MD5 integrity, cover MIME mismatches, platform farm tags (KuGou etc.), decoder errors. | Circumstantial |

Verdicts: `AI_EVIDENCE_CONVERGENT` / `LIKELY_AI` / `QUANTIZED_PRODUCTION_CONSISTENT` / `DELIVERY_CHAIN_ANOMALY` / `FILE_INTEGRITY_ANOMALY` / `INCONCLUSIVE` — every source-leaning verdict carries mandatory `alternative_hypotheses` disclosure. Design rules (docs/evidence-model.md): legs report measurements, not attributions; delivery-chain findings fuse as ONE correlated vote; absence of anomalies is never positive evidence. The timing leg is genre-gated: tracks without a steady kick grid report `N/A` for leg A instead of a guess.

判定等级：`AI_EVIDENCE_CONVERGENT`（AI 证据收敛）/ `LIKELY_AI`（倾向 AI）/ `QUANTIZED_PRODUCTION_CONSISTENT`（量化制作一致）/ `DELIVERY_CHAIN_ANOMALY`（仅交付链异常，归因保留）/ `INCONCLUSIVE`（证据不足）。设计原则（docs/evidence-model.md）：证据链只报测量不作归因；交付链发现按相关性合票；无异常永远不是正向证据。时序链按曲风门控：无稳定底鼓网格的曲子 A 链报 `N/A`，不硬判。

## Human-in-the-loop · 人工在环

When the automated legs leave a verdict-moving gap, the engine emits **task cards** (protocol 1.0, `src/akiforensics/tasks.py`): deterministic segments computed from detected features, fixed tool settings, falsifiable acceptance criteria, and **blinding by default** — cards never contain the engine's own numbers, so the human measures independently and comparison happens afterwards on both records (dual-track merge; neither side overwrites the other). Cards target iZotope RX 12 (cutoff verification, kick inspection), structured listening checklists, and stage-2 UVR5 stem separation / Pure Analyzer profiling on demand. Protocol: `docs/HUMAN_WORKFLOW.md`.

当自动链留下足以改变判定的证据缺口时，引擎生成**任务卡**（协议 1.0）：分段由检出特征算出（禁人工挑选）、工具参数写死、验收标准可证伪，且**默认盲化**——卡内不含引擎自己的测量值，人工独立测量后双轨比对（互不覆盖）。任务族覆盖 iZotope RX 12（截止验证、kick 检查）、结构化听检清单，以及按需的 UVR5 分离 / Pure Analyzer 画像（阶段 2）。协议全文：`docs/HUMAN_WORKFLOW.md`。

## Requirements · 环境要求

- Python ≥ 3.11 with `numpy`, `scipy`, `matplotlib`
- `ffmpeg` / `ffprobe` on PATH

## Local Workbench · 本地工作台

A local browser workbench wraps the engine: import audio, watch automatic
analysis, follow one RX step at a time, attach screenshots for a model-written
draft, confirm observations, and export a revision-bound report. No Markdown
sheets, IDs, or JSON fields in the main path. / 本地浏览器工作台：导入音频 → 自动分析 → 单步复核 → 截图草稿 → 一次确认 → 导出；主流程不再填表。

```bash
python -m pip install ".[workbench]"
python -m akiforensics workbench          # opens 127.0.0.1 with a session token
```

Requirements: Python ≥3.11 and ffmpeg/ffprobe on PATH; Node only to build
`web/dist`. Start/stop script: `scripts/start.cmd`. Full manual:
`docs/WORKBENCH_MANUAL.md`; acceptance record: `docs/WORKBENCH_ACCEPTANCE.md`.

运行需要 Python 与 ffmpeg；Node 仅构建界面时需要。完整说明见 `docs/WORKBENCH_MANUAL.md`。

## Usage · 用法

```bash
# from repo root / 在仓库根目录
set PYTHONPATH=src          # Windows (bash: export PYTHONPATH=src)

# single file — console summary + JSON + HTML report in ./forensics_out/<stem>_report/
python -m akiforensics analyze "track.flac"

# batch — per-file JSON + summary.csv + index.html
python -m akiforensics analyze "D:\music\suspects" --out out
python -m akiforensics analyze "D:\music\suspects" --full   # + per-file HTML

# threshold suggestion from reference corpora (EXPERIMENTAL)
python -m akiforensics calibrate --human "D:\refs\human_daw" --ai "D:\refs\known_ai"

# custom thresholds
python -m akiforensics analyze track.flac --config config/thresholds.toml
```

## Tests · 测试

```bash
python run_tests.py -v
```

Synthetic fixtures prove each leg measures what it claims: a sample-locked 128 BPM kick grid grades `timing_locked` (std ≈ 0.1 ms); the same grid with ±3 ms jitter + slow wander grades `timing_variation`; a 20.5 kHz brick wall inside FLAC grades `lossy_source_fingerprint` (and `N/A` inside MP3). A corpus-driven integration test activates when you point it at a confirmed sample:

```bash
AKIFORENSICS_CASE_FILE="D:\refs\confirmed_ai\track.flac" python run_tests.py -v   # must not grade human-side
AKIFORENSICS_CASE_FILE="D:\refs\confirmed_human\track.flac" AKIFORENSICS_EXPECT=human python run_tests.py -v
```

合成 fixtures 验证每条链测的就是它声称的：采样级锁定 128 BPM 底鼓网格判 `timing_locked`（std ≈ 0.1 ms）；同网格加 ±3 ms 抖动+慢游移判 `timing_variation`；FLAC 内 20.5 kHz 砖墙判 `lossy_source_fingerprint`（MP3 内则正确报 `N/A`）。语料驱动的集成测试：把 `AKIFORENSICS_CASE_FILE` 指向任一已确认样本（文件名任意）即自动启用，断言引擎不作出反向判定（`AKIFORENSICS_EXPECT=human` 用于已确认人类样本）。

## Calibration status · 校准状态

- Current version (see `config/thresholds.toml [meta].version` for the single source of truth): thresholds from one confirmed AI case (private reference sample, 2026-11-05) + a 7-track **Suno Reference Set** (NOT a general AI-music set; 7/7 brick wall at ~20.1 kHz; timing std 1.3–3.4 ms where measurable) + DAW physics for the human side. Human-side bounds are generous to avoid false accusations.
- Next: render a human reference set from your own DAW (quantized / unquantized, several tempi) and collect known AI output, then `calibrate` → bump threshold version.

- 当前版本（以 `config/thresholds.toml [meta].version` 为唯一事实源）：阈值来自单一确认 AI 案例（私有参考样本，2026-11-05）+ 7 首 **Suno Reference Set**（非通用 AI 音乐参考集；7/7 检出 ~20.1 kHz 砖墙；可测时序 std 1.3–3.4 ms）+ 人类侧物理先验。人类侧阈值刻意放宽以避免冤枉真人作品。
- 下一步：用你自己的 DAW 渲染人类参考集（量化/不量化、多个速度），收集已知 AI 曲，跑 `calibrate` → 升级阈值版本号。

## Known limits · 已知局限

- Broken kick patterns (two-step, ghost kicks) are handled via **main-kick cluster selection**: the grid is fitted on the strongest coherent phase cluster (typically the downbeat kick) so structural positions are never mixed; reported BPM is folded into the musical range (grid sub-harmonics resolved). Fully broken rhythms with no consistent dominant cluster (e.g. jungle) still fall back to `N/A`.
- A lossy-cutoff wall alone does **not** prove AI — humans bounce through MP3 too. It is convergence evidence, not a verdict.
- Generative models improve; thresholds are versioned config, and every report carries its provenance.

- 断裂型 kick pattern（two-step、ghost kick）通过**主 kick 簇选择**处理：网格只拟合最强且相位一致的簇（通常是小节头主 kick），不同结构位置绝不混拟；报告 BPM 折叠到音乐区间（自动解网格次谐波）。无一致主导簇的完全碎节奏（如 jungle）仍回退 `N/A`。
- 有损截止墙本身不能证明 AI——人类也会走 MP3 母带。它是收敛证据，不是判决。
- 生成式模型在进化；阈值是带版本号的配置，每份报告都携带其校准来源。

## Versioning · 版本体系

Three independent version tracks — do not conflate 三个独立版本轨道，勿混用:
- **Software**: package version (`pyproject.toml` / `__init__.py`)
- **Evidence protocol**: task-card protocol (`tasks.PROTOCOL`, current 1.0)
- **Thresholds**: calibration version (`config/thresholds.toml [meta].version`, current v0-n1.1)

## Repo layout · 目录结构

```
config/thresholds.toml    thresholds + provenance 阈值与校准来源
src/akiforensics/         engine: decode / metadata / spectral / beatgrid / verdict / tasks / report / cli / calibrate
tests/                    synthetic fixtures + unit + corpus-driven integration
docs/evidence-model.md    vocabulary, fusion rules, verdict table 证据模型
docs/HUMAN_WORKFLOW.md    human task protocol 人工任务协议（RX12/UVR5/听检/PureAnalyzer）
skill/SKILL.md            ZCode skill wrapper (not registered globally; local to this repo)
release/                  packaged versions
run_tests.py              stdlib test runner
```
