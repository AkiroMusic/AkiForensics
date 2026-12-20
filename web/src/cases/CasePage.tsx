import { useCallback, useEffect, useRef, useState } from "react";
import { api, ApiError } from "../api/client";
import type { CaseSnapshot, JobRecord, ReviewOffer } from "../api/types";
import { navigate } from "../app/router";
import { uuid } from "../app/util";
import { useLang } from "../app/lang";

interface Props {
  caseId: string;
  pollMs?: number;
}

export function CasePage({ caseId, pollMs = 1000 }: Props) {
  const { t } = useLang();
  const [snap, setSnap] = useState<CaseSnapshot | null>(null);
  const [offer, setOffer] = useState<ReviewOffer["offer"]>(null);
  const [job, setJob] = useState<JobRecord | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [stale, setStale] = useState(false);
  const timer = useRef<number | null>(null);

  const load = useCallback(async () => {
    try {
      const [next, off] = await Promise.all([
        api.getCase(caseId), api.getOffer(caseId),
      ]);
      setSnap(next);
      setOffer(off.offer);
      setError(null);
    } catch (e) {
      setError(String(e));
    }
  }, [caseId]);

  useEffect(() => { void load(); }, [load]);

  useEffect(() => {
    if (!job || (job.state !== "queued" && job.state !== "running")) return;
    timer.current = window.setInterval(async () => {
      try {
        const rec = await api.getJob(job.job_id);
        setJob(rec);
        if (rec.state === "succeeded") await load();
      } catch (e) {
        setError(String(e));
      }
    }, pollMs);
    return () => { if (timer.current) window.clearInterval(timer.current); };
  }, [job, pollMs, load]);

  const runAnalysis = async () => {
    if (!snap) return;
    try {
      const ref = await api.startAnalysis(caseId, snap.revision, uuid());
      setJob({ job_id: ref.job_id, state: ref.state, stage: "queued",
               error: null });
    } catch (e) {
      if (e instanceof ApiError && e.status === 409) {
        setStale(true); await load(); return;
      }
      setError(String(e));
    }
  };

  const startReview = async () => {
    if (!snap || !offer) return;
    try {
      const next = await api.createReview(caseId, snap.revision, uuid(),
                                          offer.finding_id);
      await load();
      navigate(`/case/${caseId}/review/${next.active_task_id}`);
    } catch (e) {
      if (e instanceof ApiError && e.status === 409) {
        setStale(true); await load(); return;
      }
      setError(String(e));
    }
  };

  const resumeTask = async (taskId: string) => {
    if (!snap) return;
    try {
      await api.advance(taskId, snap.revision, uuid(), "resume");
      await load();
      navigate(`/case/${caseId}/review/${taskId}`);
    } catch (e) {
      if (e instanceof ApiError && e.status === 409) {
        setStale(true); await load(); return;
      }
      setError(String(e));
    }
  };

  if (!snap) {
    return <section className="card">{error ?? t.loading}</section>;
  }

  const verdict = snap.analysis?.legacy_assessment;
  const stageLabel = job?.stage
    ? (t.stageLabels[job.stage] ?? job.stage)
    : "";

  return (
    <div className="stack">
      <p className="muted"><a href="#/cases">← {t.cases}</a></p>
      {stale && <div className="card banner-warn">{t.staleRefresh}</div>}
      {error && <div className="card banner-bad">{t.error}: {error}</div>}

      <section className="card">
        <div className="row" style={{ justifyContent: "space-between" }}>
          <div>
            <h2 style={{ margin: 0 }}>{snap.source.display_name}</h2>
            <p className="muted" style={{ margin: 0 }}>
              {snap.status} · rev {snap.revision} · {snap.source.duration_s.toFixed(1)} s
              · {snap.source.sample_rate} Hz · {snap.source.channels} ch
            </p>
          </div>
          <span className="pill">{snap.mode}</span>
        </div>
        {!snap.analysis && !job && (
          <div className="row" style={{ marginTop: 14 }}>
            <button className="primary" onClick={runAnalysis}>
              {t.startAnalysis}
            </button>
          </div>
        )}
        {job && job.state !== "succeeded" && (
          <p className="muted" style={{ marginTop: 12 }}>
            {job.state === "failed"
              ? `${t.analysisFailed}: ${job.error ?? ""}`
              : `${t.analysisRunning}${stageLabel}`}
          </p>
        )}
      </section>

      {verdict && (
        <section className="card banner-verdict">
          <h3 style={{ marginTop: 0 }}>{t.verdict}: <code>{verdict.verdict}</code></h3>
          {verdict.positive_evidence && (
            <p className="muted" style={{ margin: 0 }}>{verdict.positive_evidence}</p>
          )}
          {verdict.alternative_hypotheses?.length ? (
            <div style={{ marginTop: 10 }}>
              <strong>{t.alternatives}</strong>
              <ul>{verdict.alternative_hypotheses.map((a, i) =>
                <li key={i} className="muted">{a}</li>)}</ul>
            </div>
          ) : null}
          <p className="muted" style={{ marginBottom: 0 }}>{t.disclaimer}</p>
        </section>
      )}

      {verdict?.legs && (
        <section className="card">
          <h3 style={{ marginTop: 0 }}>{t.legs}</h3>
          <table>
            <thead><tr><th>Leg</th><th>Result</th><th>Note</th></tr></thead>
            <tbody>
              {Object.entries(verdict.legs).map(([leg, data]) => (
                <tr key={leg}>
                  <td>{leg}</td>
                  <td><code>{data.verdict}</code></td>
                  <td className="muted">
                    {data.interpretation_zh ?? data.why ?? ""}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </section>
      )}

      {offer && !snap.active_task_id && (
        <section className="card">
          <h3 style={{ marginTop: 0 }}>{t.reviewOffer}</h3>
          <p>{offer.reason}</p>
          <p className="muted">
            {t.interval}: {offer.interval_start_s.toFixed(2)} –{" "}
            {offer.interval_end_s.toFixed(2)} s
          </p>
          <div className="row">
            <button className="primary" onClick={startReview}>
              {t.startReview}
            </button>
          </div>
        </section>
      )}

      {snap.tasks.length > 0 && (
        <section className="card">
          <h3 style={{ marginTop: 0 }}>{t.tasks}</h3>
          <table>
            <thead><tr><th>Round</th><th>State</th><th>Interval</th><th /></tr></thead>
            <tbody>
              {snap.tasks.map((task) => (
                <tr key={task.task_id}>
                  <td>{task.round}</td>
                  <td>{task.state}</td>
                  <td className="mono">
                    {task.spec.interval_start_s.toFixed(2)} –{" "}
                    {task.spec.interval_end_s.toFixed(2)} s
                  </td>
                  <td>
                    {snap.active_task_id === task.task_id && (
                      <a href={`#/case/${caseId}/review/${task.task_id}`}>open</a>
                    )}
                    {task.state === "skipped" && (
                      <button className="ghost"
                              onClick={() => resumeTask(task.task_id)}>
                        {t.resume}
                      </button>
                    )}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </section>
      )}
    </div>
  );
}
