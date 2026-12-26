import { useEffect, useState } from "react";
import { api, type State, type Stats, type Status } from "../api";
import { Chart, type Range } from "../Chart";
import { saveChoice, savedChoice } from "../cookie";
import { Card, ErrorNote, useAction } from "../fields";
import { type Key, useLanguage } from "../i18n";
import { Problems, type Search, StatusLine } from "../StatusLine";
import { Bone, EmptyState, Stat } from "../ui";

const RANGES: Range[] = [7, 30];

type Props = { state: State; status: Status | null; search: Search };

function greeting(hour: number): Key {
  if (hour < 12) return "home.morning";
  return hour < 18 ? "home.afternoon" : "home.evening";
}

export function Home({ state, status, search }: Props) {
  const { t } = useLanguage();
  const [range, setRange] = useState<Range>(savedChoice("days", ["7", "30"]) === "30" ? 30 : 7);
  const [stats, setStats] = useState<Stats | null>(null);
  const { error, run } = useAction();
  useEffect(() => {
    let current = true;
    run(async () => {
      const loaded = await api<Stats>("GET", `/stats?days=${range}`);
      if (current) setStats(loaded);
    });
    return () => {
      current = false;
    };
  }, [range]);

  const number = (name: "applied_week" | "waiting" | "link") => stats?.[name] ?? (error ? "–" : undefined);
  const isEmpty = stats?.days.every(({ applied, link, skipped }) => applied + link + skipped === 0);
  return (
    <>
      <section className="relative isolate overflow-hidden rounded-2xl bg-hero bg-linear-to-br from-hero to-hero-glow text-on-hero rtl:bg-linear-to-bl">
        <img
          src="/mark.png"
          alt=""
          className="absolute -bottom-10 end-6 -z-10 h-[115%] w-auto max-w-none opacity-20 max-xl:-end-24 max-xl:opacity-10"
        />
        <div className="space-y-6 p-6 sm:w-2/3 md:p-8">
          <h1 className="text-2xl font-semibold tracking-tight md:text-3xl rtl:tracking-normal">
            {t(greeting(new Date().getHours()))}
            {t("list.separator")}
            <bdi>{state.config.name.trim().split(/\s+/)[0]}</bdi>
          </h1>
          {status && <StatusLine status={status} search={search} />}
        </div>
      </section>
      {status && <Problems state={state} status={status} />}
      <ErrorNote error={error} />
      <div className="grid gap-4 sm:grid-cols-3">
        <Stat icon="applied" href="#/applied" label={t("home.applied")} note={t("home.applied_note")} value={number("applied_week")} />
        <Stat icon="waiting" href="#/waiting" label={t("tab.waiting")} note={t("home.waiting_note")} value={number("waiting")} />
        <Stat icon="link" href="#/link" label={t("tab.link")} note={t("home.link_note")} value={number("link")} />
      </div>
      <Card>
        <div className="flex flex-wrap items-center justify-between gap-3">
          <h2 className="text-lg font-semibold">{t("chart.title")}</h2>
          <div className="flex gap-1 rounded-lg bg-subtle p-1">
            {RANGES.map((days) => (
              <button
                key={days}
                type="button"
                aria-pressed={range === days}
                onClick={() => {
                  saveChoice("days", `${days}`);
                  setRange(days);
                }}
                className={`rounded-md px-3 py-1 text-sm font-medium transition-colors ${
                  range === days ? "bg-surface shadow-card" : "text-muted hover:text-ink"
                }`}
              >
                {t(`chart.${days}`)}
              </button>
            ))}
          </div>
        </div>
        {!stats && !error && <Bone className="h-60 w-full" />}
        {stats && isEmpty && <EmptyState icon="search" title={t("chart.empty")} text={t("chart.empty_text")} />}
        {stats && !isEmpty && <Chart days={stats.days} />}
      </Card>
    </>
  );
}
