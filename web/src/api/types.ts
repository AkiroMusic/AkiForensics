/* Typed client mirroring the backend Pydantic contracts (see
   akiforensics/workbench/models.py). Response bodies are dicts on the
   Python side, so these interfaces are the single source of truth for the
   UI; backend contract tests cover the wire shapes. */

export interface CaseSummary {
  case_id: string;
  display_name: string;
  mode: "investigation" | "independent_review";
  head_revision: number;
  status: string;
  latest_job_state: string | null;
  updated_at: string;
}

export interface LegView {
  verdict: string;
  interpretation_zh?: string;
  why?: string;
}

export interface CaseSnapshot {
  case_id: string;
  revision: number;
  mode: "investigation" | "independent_review";
  status: string;
  source: {
    display_name: string;
    sha256: string;
    duration_s: number;
    sample_rate: number;
    channels: number;
  };
  analysis: {
    run_id: string;
    legacy_assessment: {
      verdict: string;
      positive_evidence?: string;
      alternative_hypotheses?: string[];
      legs: Record<string, LegView>;
      disclaimer?: string;
    };
    metrics?: Record<string, unknown>;
    candidate_scopes?: Array<{
      start_sample: number;
      end_sample: number;
      sample_rate: number;
    }>;
  } | null;
  tasks: Array<{
    task_id: string;
    round: number;
    state: string;
    step: number;
    spec: { interval_start_s: number; interval_end_s: number };
  }>;
  evidence: Array<Record<string, unknown>>;
  assessment: Record<string, unknown> | null;
  active_task_id: string | null;
}

export interface ReviewOffer {
  offer: {
    kind: string;
    finding_id: string;
    interval_start_s: number;
    interval_end_s: number;
    reason: string;
    blocker: string | null;
  } | null;
}

export interface JobRecord {
  job_id: string;
  state: string;
  stage: string | null;
  error: string | null;
}

export interface OperatorView {
  task_id: string;
  kind: string;
  step: "preparing" | "awaiting_material" | "needs_confirmation";
  source_alias: string;
  interval_start_s: number;
  interval_end_s: number;
  copyable_location: string | null;
  settings: Record<string, string | number>;
  instructions_zh: string[];
  intake_accepts: string[];
}

export interface ProviderProfile {
  profile_id: string;
  base_url: string;
  model_id: string;
  text_capability: string;
  image_capability: string;
}
