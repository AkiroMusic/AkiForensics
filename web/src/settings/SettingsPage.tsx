import { useEffect, useState } from "react";
import { api } from "../api/client";
import { useLang } from "../app/lang";

export function SettingsPage() {
  const { t } = useLang();
  const [baseUrl, setBaseUrl] = useState("https://api.openai.com/v1");
  const [modelId, setModelId] = useState("");
  const [apiKey, setApiKey] = useState("");
  const [configured, setConfigured] = useState(false);
  const [saved, setSaved] = useState(false);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    api.getProvider().then((res) => {
      setConfigured(res.configured);
      if (res.profile) {
        setBaseUrl(res.profile.base_url);
        setModelId(res.profile.model_id);
      }
    }).catch((e) => setError(String(e)));
  }, []);

  const save = async () => {
    setError(null);
    try {
      await api.saveProvider({
        base_url: baseUrl, model_id: modelId,
        api_key: apiKey || undefined,
      });
      setApiKey("");
      setConfigured(true);
      setSaved(true);
      window.setTimeout(() => setSaved(false), 2000);
    } catch (e) { setError(String(e)); }
  };

  return (
    <div className="stack">
      <p className="muted"><a href="#/cases">← {t.cases}</a></p>
      <section className="card">
        <h2 style={{ marginTop: 0 }}>{t.providerTitle}</h2>
        <p className="muted">{t.keyNeverStored}</p>
        <label className="field">
          <span>{t.baseUrl}</span>
          <input type="text" value={baseUrl}
                 onChange={(e) => setBaseUrl(e.target.value)} />
        </label>
        <label className="field">
          <span>{t.modelId}</span>
          <input type="text" value={modelId}
                 onChange={(e) => setModelId(e.target.value)} />
        </label>
        <label className="field">
          <span>{t.apiKey}</span>
          <input type="password" value={apiKey} autoComplete="off"
                 onChange={(e) => setApiKey(e.target.value)} />
        </label>
        <div className="row" style={{ marginTop: 14 }}>
          <button className="primary" onClick={save} disabled={!baseUrl || !modelId}>
            {t.save}
          </button>
          {configured && <span className="pill good">configured</span>}
          {saved && <span className="pill good">{t.saved}</span>}
        </div>
        {error && <p className="pill bad">{t.error}: {error}</p>}
      </section>
    </div>
  );
}
