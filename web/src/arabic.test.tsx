import { cleanup, fireEvent, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { expect, test } from "vitest";
import ar from "./ar.json";
import { CONFIG, fakeApi, goTo, open, POST, STATE, STATS, STATUS } from "./testing";

const NAMES = /antar ui|antar\.log|ChatGPT|Claude|Anthropic|OpenAI|API|Gmail|Google|PDF|Pro|Max/g;

/** Visible text and labels, without names and without data (which is marked with bdi or dir=auto). */
function untranslated(): string[] {
  const page = document.body.cloneNode(true) as HTMLElement;
  for (const data of page.querySelectorAll("bdi, [dir=auto], [lang=en], option")) data.remove();
  const labels = [...page.querySelectorAll("[aria-label],[alt],[title],[placeholder]")].flatMap((e) =>
    ["aria-label", "alt", "title", "placeholder"].map((name) => e.getAttribute(name) ?? ""),
  );
  const walker = document.createTreeWalker(page, NodeFilter.SHOW_TEXT);
  const texts = labels;
  while (walker.nextNode()) texts.push(walker.currentNode.textContent ?? "");
  return texts.filter((text) => /[A-Za-z]{2,}/.test(text.replace(NAMES, "")));
}

test("home and the lists have no English text", async () => {
  const item = { ...POST, sent_at: "2026-12-24T10:00:00+00:00" };
  fakeApi({
    "GET /state": { ...STATE, config: { ...CONFIG, tailor_cv: true }, llm: "expired", linkedin: "expired", schedule: false },
    "GET /status": {
      ...STATUS,
      schedule: false,
      last_run: "2026-12-24T10:00:00+00:00",
      last_result: { counts: { applied: 1, pending: 1, link: 1, skipped: 1, failed: 1 }, warnings: 1 },
      next_run: "2999-01-01T00:00:00+00:00",
    },
    "GET /stats?days=7": { ...STATS, days: STATS.days.map((day) => ({ ...day, applied: 1, link: 1, skipped: 1 })) },
    "GET /update": { current: "0.5.0", latest: "0.6.0", available: true, failed: true },
    "GET /task": { name: "cv-k1", state: "running", link: "", result: {}, error: null },
    "GET /posts?list=waiting&page=1": {
      items: [{ ...item, cv: "tailored" }, { ...item, key: "k2", approval: "approved" }, { ...item, key: "k3", cv: "fallback" }],
      total: 50,
    },
    "GET /posts?list=applied&page=1": { items: [{ ...item, cv: "tailored" }], total: 1 },
    "GET /posts?list=link&page=1": { items: [{ ...item, apply_url: "https://lnkd.in/x" }], total: 1 },
  });
  open("ar");
  await screen.findByText(ar["problem.llm"]);
  fireEvent.focus(await screen.findByRole("group")); // with the numbers of a day
  expect(untranslated()).toEqual([]);
  await goTo(ar["tab.waiting"]);
  await screen.findAllByRole("button", { name: ar["action.approve"] });
  expect(untranslated()).toEqual([]);
  for (const tab of ["tab.applied", "tab.link"] as const) {
    await goTo(ar[tab]);
    await screen.findByText(tab === "tab.applied" ? ar["post.signature"] : ar["post.apply"]);
    expect(untranslated()).toEqual([]);
  }
});

test("settings have no English text", async () => {
  window.location.hash = "#/settings";
  fakeApi({ "GET /state": { ...STATE, cooldown_until: "2999-01-01T00:00:00+00:00" }, "GET /task": null });
  open("ar");
  await userEvent.click(await screen.findByLabelText(new RegExp(ar["applying.auto"])));
  await userEvent.click(screen.getByRole("button", { name: ar["uninstall.show"] }));
  expect(untranslated()).toEqual([]);
  for (const way of ["llm.openai_key_hint", "llm.claude_hint", "llm.claude_key_hint"] as const) {
    await userEvent.click(screen.getByText(ar[way]));
    expect(untranslated()).toEqual([]);
  }
});

test("setup steps have no English text", async () => {
  const steps = [
    { missing: ["accepted_risks"] },
    { llm: "" },
    { missing: ["cv"] },
    { missing: ["name"] },
    null, // the details have their own test
    { missing: ["queries"] },
    { gmail: { address: "", saved: false } },
    { linkedin: "" },
  ];
  for (const [index, change] of steps.entries()) {
    if (!change) continue;
    fakeApi({
      "GET /state": { ...STATE, config: { ...CONFIG, queries: [] }, ...change },
      "GET /task": null,
    });
    open("ar");
    await screen.findByText(ar["setup.step"].replace("{number}", `${index + 1}`).replace("{count}", "10"));
    expect(untranslated(), `step ${index + 1}`).toEqual([]);
    cleanup();
  }
});

test("what the CV filled has no English text", async () => {
  const state = { ...STATE, config: { ...CONFIG, name: "", years_experience: null }, missing: ["name", "years_experience"] };
  const task = { name: "prefill", state: "running", link: "", result: {}, error: null };
  const show = (change: object) => {
    cleanup();
    fakeApi({ "GET /state": state, "GET /task": { ...task, ...change }, "PATCH /config": state });
    open("ar");
  };
  show({});
  await screen.findByText(ar["cv.reading"]);
  expect(untranslated()).toEqual([]);
  show({ state: "failed", error: { code: "cv_not_read", value: "" } });
  await screen.findByRole("button", { name: ar["cv.myself"] });
  expect(untranslated()).toEqual([]);
  show({ state: "done", result: { fields: { name: "سارة", major: "علوم" }, private: ["nationality"] } });
  await screen.findByLabelText(ar["field.name"]);
  await screen.findByText(ar["cv.check"]);
  expect(untranslated()).toEqual([]);
  await userEvent.click(screen.getByRole("button", { name: ar["action.continue"] }));
  await screen.findByLabelText(ar["field.major"]);
  expect(untranslated()).toEqual([]);
});
