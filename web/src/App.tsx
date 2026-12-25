import { useCallback, useEffect, useState } from "react";
import { api, type ApiError, type State } from "./api";
import { ErrorNote, useAction, useErrorText } from "./fields";
import { useLanguage } from "./i18n";
import { Home } from "./pages/Home";
import { Posts } from "./pages/Posts";
import { Settings } from "./pages/Settings";
import { isReady, Setup } from "./pages/Setup";
import { Layout, Nav, type PageName } from "./Sidebar";
import { Problems, useStatus } from "./StatusLine";
import { useTask } from "./task";
import { ToastProvider, useToast } from "./toast";
import { Skeleton } from "./ui";
import { UpdateNotice } from "./UpdateNotice";

const NAMES: PageName[] = ["home", "waiting", "applied", "link", "settings"];

/** The page and, on the settings page, the card: "#/settings/llm". */
function useRoute(): { page: PageName; card: string } {
  const [hash, setHash] = useState(window.location.hash);
  useEffect(() => {
    const update = () => setHash(window.location.hash);
    window.addEventListener("hashchange", update);
    return () => window.removeEventListener("hashchange", update);
  }, []);
  const [name, card = ""] = hash.replace(/^#\/?/, "").split("/");
  return { page: NAMES.find((page) => page === name) ?? "home", card };
}

export function App() {
  const [state, setState] = useState<State | null>(null);
  const [inSetup, setInSetup] = useState(false); // decided once, so that setup does not end before its last step
  const { error, run } = useAction();
  const { status, error: statusError, refresh: refreshStatus } = useStatus();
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

  const shared = { state: state!, onState: setState, onChange: refresh };
  return (
    <ToastProvider>
      {!state ? (
        <Layout>{error || statusError ? <ErrorNote error={error ?? statusError} /> : <Skeleton />}</Layout>
      ) : inSetup ? (
        <Setup {...shared} error={error ?? statusError} onFinish={() => setInSetup(false)} />
      ) : (
        <Pages {...shared} status={status} error={error} statusError={statusError} />
      )}
    </ToastProvider>
  );
}

type PagesProps = {
  state: State;
  onState: (state: State) => void;
  onChange: () => void;
  status: ReturnType<typeof useStatus>["status"];
  error: ApiError | null;
  statusError: ApiError | null;
};

/** Everything after setup. A search is followed here, so that it can end while any page is open. */
function Pages({ state, onState, onChange, status, error, statusError }: PagesProps) {
  const { t } = useLanguage();
  const { page, card } = useRoute();
  const toast = useToast();
  const errorText = useErrorText();
  const [isUpdating, setIsUpdating] = useState(false);
  const [runs, setRuns] = useState(0);
  const search = useTask("run", "/run", () => {
    onChange();
    setRuns((count) => count + 1); // the numbers and lists are loaded again
    toast(t("status.finished"));
  });
  useEffect(() => {
    if (search.error) toast(errorText(search.error), "bad");
  }, [search.error]);
  useEffect(() => {
    if (!card) window.scrollTo(0, 0);
  }, [page]);

  const isList = page !== "home" && page !== "settings";
  return (
    <Layout nav={<Nav page={page} waiting={state.waiting} />} width={isList ? "medium" : "large"}>
      <ErrorNote error={error ?? (isUpdating ? null : statusError)} />
      <UpdateNotice onUpdating={setIsUpdating} />
      {page === "home" && <Home state={state} status={status} search={search} />}
      {isList && (
        <Posts key={`${page} ${runs}`} list={page} tailors={state.config.tailor_cv} onDecision={onChange}>
          {status && <Problems state={state} status={status} />}
        </Posts>
      )}
      {page === "settings" && <Settings card={card} state={state} onState={onState} onChange={onChange} />}
    </Layout>
  );
}
