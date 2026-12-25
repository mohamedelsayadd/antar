import { useCallback, useEffect, useState } from "react";
import { api, type State } from "./api";
import { ErrorNote, useAction } from "./fields";
import { useLanguage } from "./i18n";
import { Dashboard } from "./pages/Dashboard";
import { Settings } from "./pages/Settings";
import { isReady, Setup } from "./pages/Setup";
import { StatusLine, useStatus } from "./StatusLine";
import { ToastProvider } from "./toast";
import { UpdateNotice } from "./UpdateNotice";

const SETTINGS = "#/settings";

function useHash(): string {
  const [hash, setHash] = useState(window.location.hash);
  useEffect(() => {
    const update = () => setHash(window.location.hash);
    window.addEventListener("hashchange", update);
    return () => window.removeEventListener("hashchange", update);
  }, []);
  return hash;
}

export function App() {
  const { language, setLanguage, t } = useLanguage();
  const hash = useHash();
  const [state, setState] = useState<State | null>(null);
  const [inSetup, setInSetup] = useState(false); // decided once, so that setup does not end before its last step
  const { error, run } = useAction();
  const { status, error: statusError, refresh: refreshStatus } = useStatus();
  const [isUpdating, setIsUpdating] = useState(false);
  const [runs, setRuns] = useState(0);
  const refresh = useCallback(() => {
    refreshStatus();
    return run(async () => setState(await api<State>("GET", "/state")));
  }, []);
  useEffect(() => {
    run(async () => {
      const loaded = await api<State>("GET", "/state");
      setInSetup(!isReady(loaded));
      setState(loaded);
    });
  }, []);

  const isSettings = hash.startsWith(SETTINGS);
  const link = (href: string, text: string, isCurrent: boolean) => (
    <a href={href} aria-current={isCurrent ? "page" : undefined} className={isCurrent ? "underline underline-offset-8" : ""}>
      {text}
    </a>
  );
  return (
    <ToastProvider>
      <header className="bg-primary text-on-primary">
        <div className="mx-auto flex max-w-3xl flex-wrap items-center gap-x-5 gap-y-2 px-4 py-3">
          <img src="/logo.png" alt="" className="size-10" />
          <span className="text-xl font-bold">{t("app.title")}</span>
          {state && !inSetup && (
            <nav className="flex gap-5">
              {link("#/", t("nav.dashboard"), !isSettings)}
              {link(SETTINGS, t("nav.settings"), isSettings)}
            </nav>
          )}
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
        <ErrorNote error={error ?? (isUpdating ? null : statusError)} />
        {state && inSetup && (
          <Setup state={state} onState={setState} onChange={refresh} onFinish={() => setInSetup(false)} />
        )}
        {state && !inSetup && <UpdateNotice onUpdating={setIsUpdating} />}
        {state && !inSetup && status && (
          <StatusLine
            state={state}
            status={status}
            onRun={() => {
              refresh();
              setRuns((count) => count + 1); // the lists are loaded again
            }}
          />
        )}
        {state && !inSetup && isSettings && (
          <Settings card={hash.slice(SETTINGS.length + 1)} state={state} onState={setState} onChange={refresh} />
        )}
        {state && !inSetup && !isSettings && (
          <Dashboard key={runs} waiting={state.waiting} tailors={state.config.tailor_cv} onDecision={refresh} />
        )}
      </main>
    </ToastProvider>
  );
}
