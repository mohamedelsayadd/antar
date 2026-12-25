import { fireEvent, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, expect, test, vi } from "vitest";
import ar from "./ar.json";
import { ticks } from "./Chart";
import { fakeApi, open, refuse, STATE, STATS } from "./testing";

const DAYS = STATS.days.map((day, n) => ({ ...day, applied: [0, 2, 0, 1, 0, 0, 3][n], link: n === 6 ? 1 : 0, skipped: n * 2 }));
const MONTH = Array.from({ length: 30 }, (_, n) => ({
  date: new Date(Date.UTC(2026, 10, 26 + n)).toISOString().slice(0, 10),
  applied: 1,
  link: 0,
  skipped: 0,
}));
const server = (own = {}) =>
  fakeApi({
    "GET /state": STATE,
    "GET /stats?days=7": { days: DAYS, applied_week: 6, waiting: 4, link: 21 },
    "GET /stats?days=30": { days: MONTH, applied_week: 6, waiting: 4, link: 21 },
    ...own,
  });
const chart = () => screen.findByRole("group", { name: /^Last|^آخر/ });
const bars = (date: string) =>
  [...document.querySelectorAll<HTMLElement>(`[data-day="${date}"] [data-series]`)].map((bar) => [
    bar.dataset.series,
    parseFloat(bar.style.height),
  ]);

afterEach(() => void vi.useRealTimers());

test.each([
  [8, "Good morning, Sara"],
  [13, "Good afternoon, Sara"],
  [20, "Good evening, Sara"],
])("the greeting at %i:00", async (hour, text) => {
  vi.useFakeTimers({ shouldAdvanceTime: true, now: new Date(2026, 11, 25, hour) });
  server();
  open();
  expect((await screen.findByRole("heading", { level: 1 })).textContent).toBe(text);
});

test("each number leads to its list", async () => {
  server();
  open();
  await screen.findByText("21");
  const cards = within(screen.getByRole("main")).getAllByRole("link");
  expect(cards.map((card) => [card.getAttribute("href"), card.textContent])).toEqual([
    ["#/applied", "Applied this week6In the last 7 days"],
    ["#/waiting", "Waiting for approval4Emails for you to read"],
    ["#/link", "Apply yourself21Jobs with a form or link"],
  ]);
});

test("the bars show the numbers of each day", async () => {
  server();
  open();
  expect((await chart()).getAttribute("aria-label")).toBe("Last 7 days: 6 applied, 1 to apply yourself, 42 skipped.");
  expect(document.querySelectorAll("[data-day]")).toHaveLength(7);
  expect(bars("2026-12-19")).toEqual([]);
  // The largest day has 16 posts, so the axis ends at 20.
  expect(bars("2026-12-25")).toEqual([["applied", 15], ["link", 5], ["skipped", 60]]);
  expect(screen.getByRole("row", { name: "25 Dec 2026 3 1 12" })).toBeTruthy();

  await userEvent.click(screen.getByRole("button", { name: "Skipped" }));
  expect(bars("2026-12-25")).toEqual([["applied", 75], ["link", 25]]); // the axis now ends at 4
});

test("30 days can be chosen, and it is remembered", async () => {
  const calls = server();
  const page = open();
  await chart();
  await userEvent.click(screen.getByRole("button", { name: "30 days" }));
  await waitFor(() => expect(document.querySelectorAll("[data-day]")).toHaveLength(30));
  expect(document.cookie).toContain("antar_days=30");
  page.unmount();
  calls.length = 0;
  open();
  await chart();
  expect(calls.map((call) => call.request)).not.toContain("GET /stats?days=7");
  expect(screen.getByRole("button", { name: "30 days" }).getAttribute("aria-pressed")).toBe("true");
});

test.each([
  ["en", "ArrowLeft", "24 December"],
  ["ar", "ArrowRight", "24 ديسمبر"],
] as const)("arrow keys follow the direction of the page: %s", async (language, key, text) => {
  server();
  open(language);
  const group = await chart();
  fireEvent.focus(group);
  expect(within(group).getByRole("status").textContent).toContain("25");
  fireEvent.keyDown(group, { key });
  expect(within(group).getByRole("status").textContent).toContain(text);
  fireEvent.keyDown(group, { key: "Escape" });
  expect(within(group).queryByRole("status")).toBeNull();
});

test("without any posts a message replaces the chart", async () => {
  server({ "GET /stats?days=7": STATS });
  open("ar");
  expect(await screen.findByText(ar["chart.empty"])).toBeTruthy();
  expect(document.querySelector("[data-day]")).toBeNull();
});

test("numbers that cannot be loaded do not hide the rest", async () => {
  server({ "GET /stats?days=7": refuse(500, { code: "failed", value: "" }) });
  open();
  expect((await screen.findByRole("alert")).textContent).toContain("Something went wrong");
  expect(screen.getByRole("button", { name: "Run now" })).toBeTruthy();
});

test("the axis has few and round numbers", () => {
  expect(ticks(0)).toEqual([0, 1]);
  expect(ticks(3)).toEqual([0, 1, 2, 3]);
  expect(ticks(16)).toEqual([0, 5, 10, 15, 20]);
  expect(ticks(87)).toEqual([0, 50, 100]);
  expect(ticks(130)).toEqual([0, 50, 100, 150]);
});
