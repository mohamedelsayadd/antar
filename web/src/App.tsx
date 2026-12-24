import { useCallback, useEffect, useState } from "react";
import { api, type State } from "./api";
import logo from "./assets/logo.png";
import { ErrorNote, useAction } from "./fields";
import { useLanguage } from "./i18n";
import { Dashboard } from "./pages/Dashboard";

export function App() {
  const { language, setLanguage, t } = useLanguage();
  const [state, setState] = useState<State | null>(null);
  const { error, run } = useAction();
  const refresh = useCallback(() => run(async () => setState(await api<State>("GET", "/state"))), []);
  useEffect(() => void refresh(), []);

  return (
    <>
      <header className="bg-navy text-white">
        <div className="mx-auto flex max-w-3xl flex-wrap items-center gap-x-5 gap-y-2 px-4 py-3">
          <img src={logo} alt="" className="size-10" />
          <span className="text-xl font-bold">{t("app.title")}</span>
          <button
            type="button"
            lang={language === "ar" ? "en" : "ar"}
            className="ms-auto rounded-lg border border-white/40 px-3 py-1"
            onClick={() => setLanguage(language === "ar" ? "en" : "ar")}
          >
            {language === "ar" ? "English" : "العربية"}
          </button>
        </div>
      </header>
      <main className="mx-auto max-w-3xl space-y-4 px-4 py-6">
        <ErrorNote error={error} />
        {state && <Dashboard waiting={state.waiting} onDecision={refresh} />}
      </main>
    </>
  );
}
