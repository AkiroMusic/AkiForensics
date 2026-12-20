import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { LangProvider } from "./lang";
import { CasePage } from "../cases/CasePage";
import { ReviewPage } from "../review/ReviewPage";
import { SettingsPage } from "../settings/SettingsPage";
import { CaseListPage } from "../cases/CaseListPage";

const CASE_ID = "11111111-1111-4111-8111-111111111111";
const TASK_ID = "22222222-2222-4222-8222-222222222222";

function json(body: unknown, status = 200): Response {
  return new Response(JSON.stringify(body), {
    status, headers: { "Content-Type": "application/json" },
  });
}

type Handler = (init?: RequestInit) => Response | Promise<Response>;

function routeFetch(routes: Record<string, Handler>) {
  const calls: Array<{ url: string; init?: RequestInit }> = [];
  vi.stubGlobal("fetch", vi.fn(async (url: string, init?: RequestInit) => {
    calls.push({ url, init });
    const path = String(url).split("?")[0];
    const handler = routes[path];
    if (!handler) return json({ error: "not_found", message: path }, 404);
    return handler(init);
  }));
  return calls;
}

function snapshot(over: Record<string, unknown> = {}) {
  return {
    case_id: CASE_ID, revision: 0, mode: "investigation",
    status: "imported",
    source: { display_name: "item.flac", sha256: "a".repeat(64),
              duration_s: 30, sample_rate: 44100, channels: 2 },
    analysis: null, tasks: [], evidence: [], assessment: null,
    active_task_id: null, ...over,
  };
}

const analysis = {
  run_id: "run-1", metrics: {},
  legacy_assessment: {
    verdict: "AI_EVIDENCE_CONVERGENT",
    positive_evidence: "timing variability + spectral fingerprint",
    alternative_hypotheses: ["unquantized live performance + transcode"],
    disclaimer: "hypothesis",
    legs: { spectral: { verdict: "lossy_source_fingerprint" },
            beatgrid: { verdict: "timing_variation" } },
  },
  candidate_scopes: [],
};

const operatorView = {
  task_id: TASK_ID, kind: "rx_spectral", step: "preparing",
  source_alias: "source-aaaaaaaa", interval_start_s: 10,
  interval_end_s: 20, copyable_location: "C:/managed/item.flac",
  settings: { fft_size: 8192, window: "hann" },
  instructions_zh: ["打开托管副本", "测量", "记录边界"],
  intake_accepts: ["image/png"],
};

beforeEach(() => {
  window.location.hash = "";
  Object.assign(navigator, {
    clipboard: { writeText: vi.fn().mockResolvedValue(undefined) },
  });
  localStorage.clear();
});

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

function renderUi(node: React.ReactNode) {
  return render(<LangProvider>{node}</LangProvider>);
}

describe("CasePage", () => {
  it("shows analysis stages and then the assessment", async () => {
    let jobPolls = 0;
    let analysed = false;
    routeFetch({
      [`/api/cases/${CASE_ID}`]: () => json(analysed
        ? snapshot({ revision: 1, status: "ready", analysis })
        : snapshot()),
      [`/api/cases/${CASE_ID}/offer`]: () => json({ offer: null }),
      [`/api/cases/${CASE_ID}/analysis`]: () =>
        json({ job_id: "job-1", state: "queued" }),
      "/api/jobs/job-1": () => {
        jobPolls += 1;
        if (jobPolls < 2) {
          return json({ job_id: "job-1", state: "running",
                        stage: "measure", error: null });
        }
        analysed = true;
        return json({ job_id: "job-1", state: "succeeded",
                      stage: "done", error: null });
      },
    });
    renderUi(<CasePage caseId={CASE_ID} pollMs={20} />);
    fireEvent.click(await screen.findByText("开始自动分析"));
    await screen.findByText(/测量时序与频谱/);
    await waitFor(() =>
      expect(screen.getByText(/AI_EVIDENCE_CONVERGENT/)).toBeInTheDocument());
    expect(screen.getByText(/unquantized live performance/)).toBeInTheDocument();
  });

  it("refreshes when a mutation hits a stale revision", async () => {
    let caseCalls = 0;
    routeFetch({
      [`/api/cases/${CASE_ID}`]: () => {
        caseCalls += 1;
        return json(snapshot({ revision: caseCalls }));
      },
      [`/api/cases/${CASE_ID}/offer`]: () => json({
        offer: { kind: "rx_spectral", finding_id: "hf_boundary",
                 interval_start_s: 10, interval_end_s: 20,
                 reason: "stable HF boundary", blocker: null },
      }),
      [`/api/cases/${CASE_ID}/review-tasks`]: () =>
        json({ error: "stale_revision", current_revision: 9 }, 409),
    });
    renderUi(<CasePage caseId={CASE_ID} />);
    fireEvent.click(await screen.findByText("开始复核"));
    await waitFor(() =>
      expect(screen.getByText(/已刷新到最新版本/)).toBeInTheDocument());
    expect(caseCalls).toBeGreaterThan(1);
  });
});

describe("ReviewPage", () => {
  it("shows one active step at a time and copies the interval", async () => {
    routeFetch({
      [`/api/tasks/${TASK_ID}/operator`]: () => json(operatorView),
      [`/api/cases/${CASE_ID}`]: () => json(snapshot()),
    });
    renderUi(<ReviewPage caseId={CASE_ID} taskId={TASK_ID} />);
    await screen.findByText(/source-aaaaaaaa/);
    fireEvent.click(screen.getByText("复制区间时间"));
    expect(navigator.clipboard.writeText).toHaveBeenCalledWith("10.00 – 20.00 s");
    const stepCards = document.querySelectorAll(".step-card.active");
    expect(stepCards).toHaveLength(1);
    expect(screen.getByText(/1 · 准备/)).toBeInTheDocument();
    expect(screen.getByText(/2 · 提供材料/)).toBeInTheDocument();
    expect(screen.queryByText(/cutoff/)).toBeNull();
  });

  it("skips the task and returns to the case", async () => {
    routeFetch({
      [`/api/tasks/${TASK_ID}/operator`]: () => json({
        ...operatorView, step: "awaiting_material" }),
      [`/api/cases/${CASE_ID}`]: () => json(snapshot({ revision: 1 })),
      [`/api/tasks/${TASK_ID}/advance`]: () =>
        json(snapshot({ revision: 2, tasks: [
          { task_id: TASK_ID, round: 1, state: "skipped", step: 1,
            spec: { interval_start_s: 10, interval_end_s: 20 } }],
          active_task_id: null })),
    });
    renderUi(<ReviewPage caseId={CASE_ID} taskId={TASK_ID} />);
    fireEvent.click(await screen.findByText("跳过此任务"));
    await waitFor(() =>
      expect(window.location.hash).toBe(`#/case/${CASE_ID}`));
  });
});

describe("SettingsPage", () => {
  it("saves without echoing the key and clears the input", async () => {
    const bodies: string[] = [];
    routeFetch({
      "/api/settings/provider": (init) => {
        if (init?.method === "PUT") bodies.push(String(init.body));
        return json({ configured: true });
      },
    });
    renderUi(<SettingsPage />);
    await screen.findByText("模型 API 设置");
    fireEvent.change(screen.getByLabelText(/接口地址/),
                     { target: { value: "https://api.example.test/v1" } });
    fireEvent.change(screen.getByLabelText(/模型名称/),
                     { target: { value: "model-x" } });
    const keyInput = screen.getByLabelText(/API Key/) as HTMLInputElement;
    fireEvent.change(keyInput, { target: { value: "sk-secret" } });
    fireEvent.click(screen.getByText("保存设置"));
    await waitFor(() => expect(bodies.length).toBe(1));
    expect(bodies[0]).toContain("sk-secret");  // sent once over local API
    await waitFor(() => expect(keyInput.value).toBe(""));
    expect(screen.queryByText(/sk-secret/)).toBeNull();
  });
});

describe("CaseListPage", () => {
  it("imports a file and navigates to the new case", async () => {
    routeFetch({
      "/api/cases": (init) => {
        if (init?.method === "POST") {
          return json(snapshot({ case_id: CASE_ID }));
        }
        return json([]);
      },
    });
    renderUi(<CaseListPage />);
    const input = screen.getByLabelText(/选择音频文件/) as HTMLInputElement;
    const file = new File([new Uint8Array([1, 2, 3])], "item.flac",
                          { type: "audio/flac" });
    fireEvent.change(input, { target: { files: [file] } });
    fireEvent.click(screen.getByText("导入并归档"));
    await waitFor(() =>
      expect(window.location.hash).toBe(`#/case/${CASE_ID}`));
  });
});
