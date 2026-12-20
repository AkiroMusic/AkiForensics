import { useEffect, useState } from "react";
import { api, ApiError } from "../api/client";
import type { CaseSnapshot } from "../api/types";
import { uuid } from "../app/util";
import { useLang } from "../app/lang";

interface Draft {
  draft_id: string;
  observations: Array<{
    observation_id: string;
    feature: string;
    outcome: string;
    value: number | null;
    unit: string | null;
    channel: string | null;
    note: string | null;
  }>;
  issues: string[];
}

interface Props {
  taskId: string;
  snapshot: CaseSnapshot;
  draftId: string | null;
  onExtracted: (snap: CaseSnapshot, draftId: string) => void;
  onConfirmed: (snap: CaseSnapshot) => void;
  onError: (message: string) => void;
}

export function ExtractionReview({ taskId, snapshot, draftId, onExtracted,
                                   onConfirmed, onError }: Props) {
  const { t } = useLang();
  const [draft, setDraft] = useState<Draft | null>(null);
  const [accepted, setAccepted] = useState<Record<string, boolean>>({});
  const [unknown, setUnknown] = useState<Record<string, boolean>>({});
  const [extracting, setExtracting] = useState(false);

  useEffect(() => {
    if (!draftId) return;
    api.getDraft(draftId).then((d) => {
      setDraft(d);
      setAccepted(Object.fromEntries(
        d.observations.map((o) => [o.observation_id,
                                   o.outcome !== "unreadable"])));
    }).catch((e) => onError(String(e)));
  }, [draftId, onError]);

  const runExtraction = async () => {
    setExtracting(true);
    try {
      const materials = await api.materialIds(taskId);
      const ids = materials.map((m) => m.id);
      if (ids.length === 0) {
        onError("请先添加截图或测量文件");
        return;
      }
      const consent = await api.consent(taskId, ids, ["extraction"]);
      const result = await api.extract(taskId, snapshot.revision, uuid(),
                                       consent.consent_id);
      onExtracted(result.snapshot, result.draft_id);
    } catch (e) {
      if (e instanceof ApiError && e.status === 409) {
        onError("案件状态已变化，请刷新后重试");
        return;
      }
      onError(String(e));
    } finally {
      setExtracting(false);
    }
  };

  const confirm = async () => {
    if (!draft) return;
    const acceptedIds = draft.observations
      .filter((o) => accepted[o.observation_id]
                  && !unknown[o.observation_id])
      .map((o) => o.observation_id);
    const unknownIds = draft.observations
      .filter((o) => unknown[o.observation_id])
      .map((o) => o.observation_id);
    try {
      const next = await api.confirm(taskId, snapshot.revision, uuid(),
                                     draft.draft_id, acceptedIds, unknownIds);
      onConfirmed(next);
    } catch (e) {
      if (e instanceof ApiError && e.status === 409) {
        onError("案件状态已变化，请刷新后重试");
        return;
      }
      onError(String(e));
    }
  };

  if (!draftId) {
    return (
      <div className="stack">
        <button className="primary" onClick={runExtraction}
                disabled={extracting}>
          {extracting ? "识别中…" : "识别截图内容"}
        </button>
        <p className="muted">
          识别只使用已附加的材料；结果先显示为草稿，确认后才写入证据。
        </p>
      </div>
    );
  }

  if (!draft) return <p className="muted">{t.loading}</p>;

  return (
    <div className="stack">
      <table>
        <thead>
          <tr><th>项目</th><th>读数</th><th>声道</th><th>保留</th><th>无法读取</th></tr>
        </thead>
        <tbody>
          {draft.observations.map((o) => (
            <tr key={o.observation_id}>
              <td>{o.feature}</td>
              <td className="mono">
                {o.outcome === "value" ? `${o.value} ${o.unit ?? ""}` : o.outcome}
              </td>
              <td>{o.channel ?? "—"}</td>
              <td>
                <input type="checkbox"
                       checked={!!accepted[o.observation_id]}
                       onChange={(e) => setAccepted({ ...accepted,
                         [o.observation_id]: e.target.checked })} />
              </td>
              <td>
                <input type="checkbox"
                       checked={!!unknown[o.observation_id]}
                       onChange={(e) => setUnknown({ ...unknown,
                         [o.observation_id]: e.target.checked })} />
              </td>
            </tr>
          ))}
        </tbody>
      </table>
      {draft.issues.length > 0 && (
        <ul className="muted">{draft.issues.map((i, k) => <li key={k}>{i}</li>)}</ul>
      )}
      <div className="row">
        <button className="primary" onClick={confirm}>保存观察</button>
      </div>
    </div>
  );
}
