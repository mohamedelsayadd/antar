import { useCallback, useEffect, useState } from "react";
import { api, ApiError, type State, type Status } from "./api";
import { Button, Card, Notice } from "./fields";
import { type Key, useLanguage } from "./i18n";

const COUNTS = ["applied", "pending", "link", "skipped", "failed"] as const;

/** Also tells the background server that a page is open, so it must run on every page. */
export function useStatus() {
  const [status, setStatus] = useState<Status | null>(null);
  const [error, setError] = useState<ApiError | null>(null);
  const refresh = useCallback(async () => {
    try {
      setStatus(await api<Status>("GET", "/status"));
      setError(null);
    } catch (e) {
      setError(e instanceof ApiError ? e : new ApiError("failed"));
    }
  }, []);
  useEffect(() => {
    refresh();
    const timer = setInterval(refresh, 60_000);
    return () => clearInterval(timer);
  }, []);
  return { status, error, refresh };
}

const isPaused = ({ cooldown_until }: Status) => !!cooldown_until && new Date(cooldown_until) > new Date();

type Search = { start: () => void; running: boolean; busy: boolean };

export function StatusLine({ status, search }: { status: Status; search: Search }) {
  const { t, date } = useLanguage();
  const isRunning = search.running || status.running;
  const isSoon = !!status.next_run && new Date(status.next_run) <= new Date();

  return (
    <Card>
      <div className="flex flex-wrap items-center justify-between gap-4">
        <div className="space-y-1">
          <p className="font-semibold">
            <span aria-hidden className={`me-2 inline-block size-3 rounded-full ${status.schedule ? "bg-good" : "bg-control"}`} />
            {t(status.schedule ? "status.on" : "status.off")}
          </p>
          <p role="status">
            {isRunning
              ? t("status.running")
              : status.last_run
                ? t("status.last", { date: date(status.last_run) })
                : t("status.never")}
          </p>
          {!isRunning && status.last_result && <Result {...status.last_result} />}
          {!isRunning && !isPaused(status) && status.next_run && (
            <p>{isSoon ? t("status.next_soon") : t("status.next", { date: date(status.next_run) })}</p>
          )}
        </div>
        <Button onClick={search.start} disabled={search.busy || isRunning}>
          {t(isRunning ? "status.running" : "status.run")}
        </Button>
      </div>
    </Card>
  );
}

/** What stops new applications from arriving, so that an empty list is not a mystery. */
export function Problems({ state, status }: { state: State; status: Status }) {
  const { t, date } = useLanguage();
  return (
    <>
      {isPaused(status) && <Notice look="warning">{t("linkedin.paused", { date: date(status.cooldown_until) })}</Notice>}
      {state.llm === "expired" && <Problem text="problem.llm" card="llm" />}
      {state.linkedin === "expired" && <Problem text="problem.linkedin" card="linkedin" />}
      {!status.schedule && <Problem text="problem.schedule" card="schedule" />}
    </>
  );
}

function Result({ counts, warnings }: NonNullable<Status["last_result"]>) {
  const { t } = useLanguage();
  const parts = COUNTS.filter((name) => counts[name]).map((name) => t(`count.${name}`, { number: counts[name] }));
  return (
    <>
      <p>{parts.length ? parts.join(" · ") : t("count.none")}</p>
      {warnings > 0 && <p className="text-warn">{t("count.warnings", { number: warnings })}</p>}
    </>
  );
}

function Problem({ text, card }: { text: Key; card: string }) {
  const { t } = useLanguage();
  return (
    <Notice look="warning">
      {t(text)}{" "}
      <a href={`#/settings/${card}`} className="font-semibold underline">
        {t("problem.fix")}
      </a>
    </Notice>
  );
}
