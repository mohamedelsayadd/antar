import { useCallback, useEffect, useState } from "react";
import { api, type State } from "./api";
import logo from "./assets/logo.png";
import { ErrorNote, Notice, useAction } from "./fields";
import { useLanguage } from "./i18n";
import { Dashboard } from "./pages/Dashboard";
import { Settings } from "./pages/Settings";
import { isReady, Setup } from "./pages/Setup";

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
  const refresh = useCallback(() => run(async () => setState(await api<State>("GET", "/state"))), []);
  useEffect(() => {
    run(async () => {
      const loaded = await api<State>("GET", "/state");
      setInSetup(!isReady(loaded));
      setState(loaded);
    });
  }, []);

  const link = (href: string, text: string, isCurrent: boolean) => (
    <a href={href} aria-current={isCurrent ? "page" : undefined} className={isCurrent ? "underline underline-offset-8" : ""}>
      {text}
    </a>
  );
  return (
    <>
      <header className="bg-navy text-white">
        <div className="mx-auto flex max-w-3xl flex-wrap items-center gap-x-5 gap-y-2 px-4 py-3">
          <img src={logo} alt="" className="size-10" />
          <span className="text-xl font-bold">{t("app.title")}</span>
          {state && !inSetup && (
            <nav className="flex gap-5">
              {link("#/", t("nav.dashboard"), hash !== SETTINGS)}
              {link(SETTINGS, t("nav.settings"), hash === SETTINGS)}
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
        <ErrorNote error={error} />
        {state && inSetup && (
          <Setup state={state} onState={setState} onChange={refresh} onFinish={() => setInSetup(false)} />
        )}
        {state && !inSetup && <Problems state={state} />}
        {state && !inSetup && hash === SETTINGS && <Settings state={state} onState={setState} onChange={refresh} />}
        {state && !inSetup && hash !== SETTINGS && (
          <Dashboard waiting={state.waiting} tailors={state.config.tailor_cv} onDecision={refresh} />
        )}
      </main>
    </>
  );
}

/** What stops new applications from arriving, so that an empty dashboard is not a mystery. */
function Problems({ state }: { state: State }) {
  const { t } = useLanguage();
  return (
    <>
      {state.llm === "expired" && <Notice look="warning">{t("problem.llm")}</Notice>}
      {state.linkedin === "expired" && <Notice look="warning">{t("problem.linkedin")}</Notice>}
      {!state.schedule && <Notice look="warning">{t("problem.schedule")}</Notice>}
    </>
  );
}
