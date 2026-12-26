import { act, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, expect, test, vi } from "vitest";
import { page } from "./api";
import { fakeApi, goTo, open, POST, refuse, STATE, STATUS } from "./testing";

const LIST = "GET /posts?list=waiting&page=1";
const dashboard = { "GET /state": STATE, [LIST]: { items: [], total: 0 } };
const click = async (name: string) => userEvent.click(await screen.findByRole("button", { name }));

afterEach(() => {
  vi.useRealTimers();
  vi.restoreAllMocks();
});

test("the last and the next search", async () => {
  const counts = { skipped: 4, applied: 2, new: 1 };
  fakeApi({
    ...dashboard,
    "GET /status": {
      ...STATUS,
      last_run: "2026-12-24T10:05:00+00:00",
      last_result: { counts, warnings: 1 },
      next_run: "2999-12-24T11:00:00+00:00",
    },
  });
  open();
  await screen.findByText("Antar searches by itself every hour");
  expect(screen.getByText(/^Last search: 24 Dec 2026/)).toBeTruthy();
  expect(screen.getByText("Applied: 2 · Skipped: 4")).toBeTruthy();
  expect(screen.getByText(/^Warnings: 1/)).toBeTruthy();
  expect(screen.getByText(/^Next search: about 24 Dec 2999/)).toBeTruthy();
});

test("a search that is due", async () => {
  fakeApi({ ...dashboard, "GET /status": { ...STATUS, next_run: "2020-01-01T00:00:00+00:00" } });
  open();
  await screen.findByText("Next search: within half an hour");
  expect(screen.getByText("No search yet.")).toBeTruthy();
});

test("Run now shows the result, and the list is loaded again on any page", async () => {
  const task = { name: "run", state: "running", link: "", result: {}, error: null };
  let polls = 0;
  let isDone = false;
  const calls = fakeApi({
    ...dashboard,
    [LIST]: () => (isDone ? { items: [POST], total: 1 } : { items: [], total: 0 }),
    "GET /status": () =>
      isDone ? { ...STATUS, last_run: "2026-12-24T10:05:00+00:00", last_result: { counts: {}, warnings: 0 } } : STATUS,
    "GET /task": () => {
      if (polls++ === 0) return null;
      isDone = true;
      return { ...task, state: "done" };
    },
    "POST /run": task,
  });
  open();
  await click("Run now");
  expect((await screen.findByRole("button", { name: "Searching now…" })) as HTMLButtonElement).toHaveProperty("disabled", true);
  await goTo("Waiting for approval");
  await screen.findByText(/^Nothing is waiting for you/);
  await screen.findByRole("button", { name: "Approve and send" }, { timeout: 3000 });
  expect(screen.getByText("The search is finished.")).toBeTruthy();
  await goTo("Home");
  expect(await screen.findByText("Nothing new was found.")).toBeTruthy();
  expect(calls.filter((c) => c.request === "POST /run")).toHaveLength(1);
});

test("Run now during another search says busy", async () => {
  const failed = { name: "run", state: "failed", link: "", result: {}, error: { code: "busy", value: "" } };
  fakeApi({ ...dashboard, "POST /run": failed });
  open();
  await click("Run now");
  expect((await screen.findByRole("alert")).textContent).toContain("Antar is busy");
});

test("each problem has a link to the card that fixes it", async () => {
  fakeApi({
    ...dashboard,
    "GET /state": { ...STATE, llm: "expired", linkedin: "expired" },
    "GET /status": { ...STATUS, schedule: false },
  });
  open();
  const links = await screen.findAllByRole("link", { name: "Fix" });
  expect(links.map((link) => link.getAttribute("href"))).toEqual([
    "#/settings/llm",
    "#/settings/linkedin",
    "#/settings/schedule",
  ]);
  const seen: string[] = [];
  Element.prototype.scrollIntoView = function () {
    seen.push(this.id);
  };
  await userEvent.click(links[1]);
  await waitFor(() => expect(seen).toEqual(["linkedin"]));
});

test("an open page asks for the status every minute, also in setup, and says when Antar stopped", async () => {
  vi.useFakeTimers({ shouldAdvanceTime: true });
  const answers: Record<string, unknown> = { "GET /state": { ...STATE, linkedin: "" }, "GET /status": STATUS };
  const calls = fakeApi(new Proxy(answers, {}));
  open();
  await screen.findByText("Step 8 of 10");
  const asked = () => calls.filter((c) => c.request === "GET /status").length;
  const before = asked();
  await act(() => vi.advanceTimersByTimeAsync(120_000));
  expect(asked()).toBe(before + 2);
  vi.stubGlobal("fetch", () => Promise.reject(new TypeError("offline")));
  await act(() => vi.advanceTimersByTimeAsync(60_000));
  expect(screen.getByRole("alert").textContent).toContain("Click its icon");
});

const available = { current: "0.5.0", latest: "0.6.0", available: true, failed: false };

test("an update restarts the server and loads the page again", async () => {
  vi.useFakeTimers({ shouldAdvanceTime: true });
  const reload = vi.spyOn(page, "reload").mockImplementation(() => {});
  let answers = 0;
  const calls = fakeApi({
    ...dashboard,
    "GET /update": () => {
      answers++;
      if (answers === 3) throw new Error("the server is gone");
      return answers < 4 ? available : { ...available, current: "0.6.0", available: false };
    },
    "POST /update": {},
  });
  open();
  await screen.findByText("A new version (0.6.0) is available.");
  await click("Update");
  await screen.findByText(/^Updating/);
  await act(() => vi.advanceTimersByTimeAsync(4500));
  expect(reload).not.toHaveBeenCalled(); // the old server still answered once, then none did
  await act(() => vi.advanceTimersByTimeAsync(2000));
  expect(reload).toHaveBeenCalledOnce();
  expect(calls.some((c) => c.request === "POST /update")).toBe(true);
});

test("a failed update shows the install line", async () => {
  fakeApi({ ...dashboard, "GET /update": { ...available, failed: true } });
  open();
  expect((await screen.findByRole("alert")).textContent).toContain("The update did not work");
  expect(screen.getByText(/install\.sh \| sh$/)).toBeTruthy();
});

test("a server that does not come back shows the install line", async () => {
  vi.useFakeTimers({ shouldAdvanceTime: true });
  let isGone = false;
  fakeApi({
    ...dashboard,
    "GET /update": () => {
      if (isGone) throw new Error("the server is gone");
      return available;
    },
    "POST /update": () => {
      isGone = true;
      return {};
    },
  });
  open();
  await click("Update");
  await screen.findByText(/^Updating/);
  await act(() => vi.advanceTimersByTimeAsync(181_000));
  expect(screen.getByText(/install\.sh \| sh$/)).toBeTruthy();
});

test.each([
  ["busy", false, "busy with another step"],
  ["job_running", false, "running a job that started 3 min ago"],
  ["update_not_possible", true, "cannot update itself"],
])("an update that is refused: %s", async (code, needsHelp, text) => {
  fakeApi({ ...dashboard, "GET /update": available, "POST /update": refuse(400, { code, value: "3" }) });
  open();
  await click("Update");
  expect((await screen.findByRole("alert")).textContent).toContain(text);
  expect(!!screen.queryByText(/install\.sh \| sh$/)).toBe(needsHelp);
});
