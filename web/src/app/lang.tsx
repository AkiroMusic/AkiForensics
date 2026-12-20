import { createContext, useContext, useEffect, useState } from "react";
import type { ReactNode } from "react";
import { en, zh } from "../locales";
import type { Lang, Strings } from "../locales";

export interface LangState {
  lang: Lang;
  t: Strings;
  toggle: () => void;
}

const LangContext = createContext<LangState>({
  lang: "zh", t: zh, toggle: () => {},
});

export function LangProvider({ children }: { children: ReactNode }) {
  const [lang, setLang] = useState<Lang>(() =>
    (localStorage.getItem("akif.lang") as Lang) ?? "zh");
  useEffect(() => { localStorage.setItem("akif.lang", lang); }, [lang]);
  const value: LangState = {
    lang,
    t: lang === "zh" ? zh : en,
    toggle: () => setLang(lang === "zh" ? "en" : "zh"),
  };
  return <LangContext.Provider value={value}>{children}</LangContext.Provider>;
}

export function useLang(): LangState {
  return useContext(LangContext);
}
