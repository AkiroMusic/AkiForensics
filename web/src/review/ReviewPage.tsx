import { useCallback, useEffect, useState } from "react";
import { api, ApiError } from "../api/client";
import type { CaseSnapshot, OperatorView } from "../api/types";
import { navigate } from "../app/router";
import { copyText, intervalLabel, mmss, uuid } from "../app/util";
import { useLang } from "../app/lang";
import { ExtractionReview } from "./ExtractionReview";

interface Props {
  caseId: string;
  taskId: string;
}

export function ReviewPage({ caseId, taskId }: Props) {
  const { t } = useLang();
  const [view, setView] = useState<OperatorView | null>(null);
  const [snap, setSnap] = useState<CaseSnapshot | null>(null);
  const [attached, setAttached] = useState(0);
  const [draftId, setDraftId] = useState<string | null>(null);
  const [copied, setCopied] = useState<string | null>(null);
  const [stale, setStale] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const load = useCallback(async () => {
    try {
      const [v, s] = await Promise.all([
        api.operatorView(taskId), api.getCase(caseId),
      ]);
      setView(v); setSnap(s); setError(null);
    } catch (e) { setError(String(e)); }
  }, [caseId, taskId]);

  useEffect(() => { void load(); }, [load]);

  useEffect(() => {
    if (view?.step === "needs_confirmation" && !draftId) {
      api.latestDraft(taskId)
        .then((d) => setDraftId(d.draft_id))
        .catch(() => setDraftId(null));
    }
  }, [view, taskId, draftId]);

  const copy = async (label: string, text: string) => {
    await copyText(text);
    setCopied(label);
    window.setTimeout(() => setCopied(null), 1500);
  };

  const act = async (action: string) => {
    if (!snap) return;
    try {
      const next = await api.advance(taskId, snap.revision, uuid(), action);
      setSnap(next);
      if (action === "skip" || action === "mark_inconclusive") {
        navigate(`/case/${caseId}`);
        return;
      }
      await load();
    } catch (e) {
      if (e instanceof ApiError && e.status === 409) {
        setStale(true); await load(); return;
      }
      setError(String(e));
    }
  };

  const attach = async (file: File | null) => {
    if (!file || !snap) return;
    const kind = file.type === "application/json" ? "measurement_json"
      : "screenshot";
    try {
      await api.attachArtifact(taskId, snap.revision, uuid(), kind, file);
      setAttached((n) => n + 1);
      await load();
    } catch (e) {
      if (e instanceof ApiError && e.status === 409) {
        setStale(true); await load(); return;
      }
      setError(String(e));
    }
  };

  if (!view || !snap) {
    return <section className="card">{error ?? t.loading}</section>;
  }

  const step = view.step;
  const interval = intervalLabel(view.interval_start_s, view.interval_end_s);

  return (
    <div className="stack">
      <p className="muted">
        <a href={`#/case/${caseId}`}>← {t.backToCase}</a>
      </p>
      {stale && <div className="card banner-warn">{t.staleRefresh}</div>}
      {error && <div className="card banner-bad">{t.error}: {error}</div>}

      <section className="card">
        <h2 style={{ marginTop: 0 }}>{t.reviewOffer} · {view.source_alias}</h2>
        <p className="muted" style={{ marginTop: 0 }}>
          {t.interval}: <span className="mono">{interval}</span>{" · "}
          <span className="mono">{mmss(view.interval_start_s)} – {mmss(view.interval_end_s)}</span>
        </p>
      </section>

      <section className={`step-card ${step === "preparing" ? "active" : ""}`}>
        <div className="step-title">1 · {t.stepPrepare}</div>
        <div className="row">
          <button onClick={() => copy("loc", view.copyable_location ?? "")}>
            {t.copyLocation}
          </button>
          <button onClick={() => copy("int", interval)}>
            {t.copyInterval}
          </button>
          {copied && <span className="pill good">{t.copied}</span>}
        </div>
        <p className="muted" style={{ marginBottom: 4 }}>{t.settingsLabel}</p>
        <table>
          <tbody>
            {Object.entries(view.settings).map(([k, v]) => (
              <tr key={k}><td>{k}</td><td className="mono">{String(v)}</td></tr>
            ))}
          </tbody>
        </table>
        <p className="muted" style={{ marginBottom: 4 }}>{t.instructions}</p>
        <ol className="steps">
          {view.instructions_zh.map((line, i) => <li key={i}>{line}</li>)}
        </ol>
        {step === "preparing" && (
          <button className="primary" onClick={() => act("prepared")}>
            {t.prepared}
          </button>
        )}
      </section>

      <section className={`step-card ${step === "awaiting_material" ? "active" : ""}`}>
        <div className="step-title">2 · {t.stepMaterial}</div>
        <div className="row">
          <input type="file" accept="image/png,image/jpeg,application/json"
                 onChange={(e) => attach(e.target.files?.[0] ?? null)} />
          {attached > 0 && (
            <span className="pill good">{t.attachedCount}{attached}</span>
          )}
        </div>
        <div className="row" style={{ marginTop: 10 }}>
          <button className="ghost" onClick={() => act("skip")}>{t.skip}</button>
        </div>
      </section>

      <section className={`step-card ${step === "needs_confirmation" ? "active" : ""}`}>
        <div className="step-title">3 · {t.stepConfirm}</div>
        {step === "needs_confirmation" ? (
          <ExtractionReview
            taskId={taskId}
            snapshot={snap}
            draftId={draftId}
            onExtracted={(next, did) => { setSnap(next); setDraftId(did); }}
            onConfirmed={(next) => { setSnap(next); navigate(`/case/${caseId}`); }}
            onError={setError}
          />
        ) : (
          <p className="muted">{t.confirmPending}</p>
        )}
      </section>
    </div>
  );
}
