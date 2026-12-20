import { useEffect } from "react";
import { initSession } from "../api/client";
import { LangProvider, useLang } from "./lang";
import { navigate, useRoute } from "./router";
import { CaseListPage } from "../cases/CaseListPage";
import { CasePage } from "../cases/CasePage";
import { ReviewPage } from "../review/ReviewPage";
import { SettingsPage } from "../settings/SettingsPage";

function Shell() {
  const { t, lang, toggle } = useLang();
  const route = useRoute();
  useEffect(() => { initSession(); }, []);

  return (
    <div className="app">
      <header className="top">
        <h1 onClick={() => navigate("/cases")} style={{ cursor: "pointer" }}>
          {t.appTitle}
        </h1>
        <nav className="tabs">
          <button className="ghost" onClick={() => navigate("/cases")}>
            {t.cases}
          </button>
          <button className="ghost" onClick={() => navigate("/settings")}>
            {t.settings}
          </button>
          <button className="ghost" onClick={toggle}>{lang === "zh" ? "EN" : "中"}</button>
        </nav>
      </header>

      {route.name === "cases" && <CaseListPage />}
      {route.name === "case" && <CasePage caseId={route.caseId} />}
      {route.name === "review" && (
        <ReviewPage caseId={route.caseId} taskId={route.taskId} />
      )}
      {route.name === "settings" && <SettingsPage />}
    </div>
  );
}

export function App() {
  return (
    <LangProvider>
      <Shell />
    </LangProvider>
  );
}
