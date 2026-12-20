import { useEffect, useState } from "react";
import { api } from "../api/client";
import type { CaseSummary } from "../api/types";
import { navigate } from "../app/router";
import { uuid } from "../app/util";
import { useLang } from "../app/lang";

export function CaseListPage() {
  const { t } = useLang();
  const [cases, setCases] = useState<CaseSummary[]>([]);
  const [file, setFile] = useState<File | null>(null);
  const [mode, setMode] = useState("investigation");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const refresh = () => {
    api.listCases().then(setCases).catch((e) => setError(String(e)));
  };
  useEffect(refresh, []);

  const doImport = async () => {
    if (!file) return;
    setBusy(true);
    setError(null);
    try {
      const snap = await api.importCase(file, mode, uuid());
      navigate(`/case/${snap.case_id}`);
    } catch (e) {
      setError(String(e));
    } finally {
      setBusy(false);
    }
  };

  return (
    <div className="stack">
      <section className="card">
        <h2 style={{ marginTop: 0 }}>{t.importAudio}</h2>
        <div className="grid-2">
          <div>
            <label className="field">
              <span>{t.chooseFile}</span>
              <input type="file" accept="audio/*"
                     onChange={(e) => setFile(e.target.files?.[0] ?? null)} />
            </label>
            <label className="field">
              <span>Mode</span>
              <select value={mode} onChange={(e) => setMode(e.target.value)}>
                <option value="investigation">{t.modeInvestigation}</option>
                <option value="independent_review">{t.modeReview}</option>
              </select>
            </label>
            <div className="row" style={{ marginTop: 14 }}>
              <button className="primary" disabled={!file || busy}
                      onClick={doImport}>
                {t.importAction}
              </button>
              {busy && <span className="muted">{t.loading}</span>}
            </div>
            {error && <p className="pill bad">{t.error}: {error}</p>}
          </div>
          <div className="muted">
            <p>音频会被复制进受管案件目录，并保留 SHA-256；原文件不会被修改。</p>
            <p>The audio is copied into a managed case directory with its
              SHA-256; the original file is never modified.</p>
          </div>
        </div>
      </section>

      <section className="card">
        <h2 style={{ marginTop: 0 }}>{t.cases}</h2>
        {cases.length === 0 && <p className="muted">{t.emptyCases}</p>}
        <table>
          <thead>
            <tr><th>Name</th><th>Status</th><th>Rev</th><th /></tr>
          </thead>
          <tbody>
            {cases.map((c) => (
              <tr key={c.case_id}>
                <td>{c.display_name}</td>
                <td>{c.status}</td>
                <td>{c.head_revision}</td>
                <td><a href={`#/case/${c.case_id}`}>open</a></td>
              </tr>
            ))}
          </tbody>
        </table>
      </section>
    </div>
  );
}
