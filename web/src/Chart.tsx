import { type KeyboardEvent, useState } from "react";
import type { Day } from "./api";
import { type Key, useLanguage } from "./i18n";

export type Range = 7 | 30;

const SERIES = [
  { name: "applied", text: "tab.applied", colour: "border border-chart-applied-edge bg-chart-applied" },
  { name: "link", text: "tab.link", colour: "bg-chart-link" },
  { name: "skipped", text: "chart.skipped", colour: "bg-chart-skipped" },
] as const satisfies { name: keyof Day; text: Key; colour: string }[];
type Series = (typeof SERIES)[number]["name"];

const LABEL_EVERY = { 7: 1, 30: 7 };

/** Round numbers for the axis, from 0 to at least `max`. */
export function ticks(max: number): number[] {
  const least = Math.max(max / 4, 1);
  const power = 10 ** Math.floor(Math.log10(least));
  const step = [1, 2, 5, 10].map((n) => n * power).find((n) => n >= least)!;
  return Array.from({ length: Math.max(Math.ceil(max / step), 1) + 1 }, (_, index) => index * step);
}

/** Applications per day as stacked bars. The page direction also sets the direction of time. */
export function Chart({ days }: { days: Day[] }) {
  const { language, t, day } = useLanguage();
  const [hidden, setHidden] = useState<Series[]>([]);
  const [active, setActive] = useState<number | null>(null);
  const shown = SERIES.filter(({ name }) => !hidden.includes(name));
  const totals = days.map((item) => shown.reduce((sum, { name }) => sum + item[name], 0));
  const axis = ticks(Math.max(...totals));
  const top = axis.at(-1)!;
  const range = days.length as Range;
  const sum = (name: Series) => days.reduce((total, item) => total + item[name], 0);
  const summary = t("chart.summary", {
    range: t(`chart.${range}`),
    applied: sum("applied"),
    link: sum("link"),
    skipped: sum("skipped"),
  });

  function onKeyDown(event: KeyboardEvent) {
    if (event.key === "Escape") return setActive(null);
    if (event.key !== "ArrowLeft" && event.key !== "ArrowRight") return;
    event.preventDefault();
    const isLater = (event.key === "ArrowRight") === (language !== "ar");
    setActive((old) => Math.min(Math.max((old ?? days.length - 1) + (isLater ? 1 : -1), 0), days.length - 1));
  }

  return (
    <div className="relative space-y-5">
      <div className="flex gap-3 pt-2">
        <div aria-hidden className="relative h-60 w-7 shrink-0 text-xs text-muted tabular-nums">
          {axis.map((value) => (
            <span key={value} className="absolute end-0 translate-y-1/2" style={{ bottom: `${(value / top) * 100}%` }}>
              {value}
            </span>
          ))}
        </div>
        <div className="min-w-0 grow">
          <div
            role="group"
            tabIndex={0}
            aria-label={summary}
            onKeyDown={onKeyDown}
            onFocus={() => setActive((old) => old ?? days.length - 1)}
            onBlur={() => setActive(null)}
            onMouseLeave={() => setActive(null)}
            className="relative h-60 rounded-sm"
          >
            {axis.map((value) => (
              <div
                key={value}
                className={`absolute inset-x-0 border-t ${value ? "border-line" : "border-control/50"}`}
                style={{ bottom: `${(value / top) * 100}%` }}
              />
            ))}
            <div aria-hidden className="absolute inset-0 flex">
              {days.map((item, index) => (
                <div
                  key={item.date}
                  data-day={item.date}
                  onMouseEnter={() => setActive(index)}
                  className={`flex h-full flex-1 flex-col-reverse items-center gap-0.5 rounded-t-md transition-colors ${
                    index === active ? "bg-ink/5" : ""
                  }`}
                >
                  {shown.map(
                    ({ name, colour }) =>
                      item[name] > 0 && (
                        <div
                          key={name}
                          data-series={name}
                          className={`min-h-1 w-3/5 max-w-10 rounded-xs last:rounded-t-md ${range === 30 ? "sm:last:rounded-t-sm" : ""} ${colour}`}
                          style={{ height: `${(item[name] / top) * 100}%` }}
                        />
                      ),
                  )}
                </div>
              ))}
            </div>
            {active !== null && days[active] && (
              <Tooltip item={days[active]} at={(active + 0.5) / days.length} height={totals[active] / top} />
            )}
          </div>
          <div aria-hidden className="mt-2 flex h-4 text-xs text-muted">
            {days.map((item, index) => (
              <span key={item.date} className={`flex w-0 grow whitespace-nowrap ${range === 30 && index === 29 ? "justify-end" : "justify-center"}`}>
                {(days.length - 1 - index) % LABEL_EVERY[range] === 0 &&
                  day(item.date, range === 7 ? { weekday: "short" } : { day: "numeric", month: "short" })}
              </span>
            ))}
          </div>
        </div>
      </div>
      <div className="flex flex-wrap justify-center gap-2">
        {SERIES.map(({ name, text, colour }) => {
          const isShown = !hidden.includes(name);
          return (
            <button
              key={name}
              type="button"
              aria-pressed={isShown}
              onClick={() => setHidden(isShown ? [...hidden, name] : hidden.filter((other) => other !== name))}
              className={`flex items-center gap-2 rounded-lg px-2.5 py-1.5 text-sm transition-colors hover:bg-subtle ${
                isShown ? "" : "text-muted line-through"
              }`}
            >
              <span className={`size-3 rounded-sm ${isShown ? colour : "border border-control"}`} />
              {t(text)}
            </button>
          );
        })}
      </div>
      <div className="sr-only">
        <table>
          <caption>{t("chart.title")}</caption>
          <thead>
            <tr>
              <th>{t("chart.day")}</th>
              {SERIES.map(({ name, text }) => (
                <th key={name}>{t(text)}</th>
              ))}
            </tr>
          </thead>
          <tbody>
            {days.map((item) => (
              <tr key={item.date}>
                <th>{day(item.date, { dateStyle: "medium" })}</th>
                {SERIES.map(({ name }) => (
                  <td key={name}>{item[name]}</td>
                ))}
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </div>
  );
}

/** Stands above its bar. Moving it back by its own share keeps it inside the chart at both ends. */
function Tooltip({ item, at, height }: { item: Day; at: number; height: number }) {
  const { language, t, day } = useLanguage();
  const back = (language === "ar" ? 1 : -1) * at * 100;
  return (
    <div
      role="status"
      className="pointer-events-none absolute z-10 mb-2 w-max min-w-44 rounded-lg border border-line bg-surface p-3 text-sm shadow-float"
      style={{ insetInlineStart: `${at * 100}%`, bottom: `${height * 100}%`, transform: `translateX(${back}%)` }}
    >
      <p className="mb-2 font-medium">{day(item.date, { weekday: "long", day: "numeric", month: "long" })}</p>
      {[...SERIES].reverse().map(({ name, text, colour }) => (
        <p key={name} className="flex items-center gap-2 py-0.5">
          <span className={`size-2.5 rounded-xs ${colour}`} />
          <span className="grow text-muted">{t(text)}</span>
          <span className="ps-4 font-medium tabular-nums">{item[name]}</span>
        </p>
      ))}
    </div>
  );
}
