import { screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { expect, test } from "vitest";
import type { State } from "./api";
import { CONFIG, fakeApi, open, refuse, STATE } from "./testing";

const click = async (name: string) => userEvent.click(await screen.findByRole("button", { name }));
const EMPTY: State = {
  ...STATE,
  config: { ...CONFIG, name: "", job_titles: [], queries: [], years_experience: null, llm_model: "", accepted_risks: false },
  missing: ["name", "job_titles", "queries", "llm_model", "years_experience", "accepted_risks", "cv"],
  llm: "",
  linkedin: "",
  gmail: { address: "", saved: false },
  schedule: false,
};

const task = (name: string, result: object) => ({ name, state: "done", link: "", result, error: null });
const FAILED = { name: "prefill", state: "failed", link: "", result: {}, error: { code: "llm_failed", value: "" } };
const READ = task("prefill", {
  fields: { name: "Sara Ali", job_titles: ["AI Engineer", "ML Engineer"], current_company: "Nile Labs", years_experience: 2 },
  private: ["nationality"],
});
const NO_CV: Partial<State> = { config: { ...CONFIG, name: "", years_experience: null }, missing: ["cv", "name", "years_experience"] };
const input = (label: string) => screen.findByLabelText(label) as Promise<HTMLInputElement>;
const upload = async () =>
  userEvent.upload(await screen.findByLabelText(/Choose your CV/), new File(["%PDF"], "cv.pdf", { type: "application/pdf" }));

/** A small server: config changes are stored, and the steps succeed at once. */
function server(state: State, own: Record<string, unknown> = {}) {
  const change = (changes: Partial<State>) => (state = { ...state, ...changes });
  const without = (...names: string[]) => state.missing.filter((name) => !names.includes(name));
  return fakeApi({
    "GET /state": () => state,
    "GET /task": null,
    "GET /posts?list=waiting&page=1": { items: [], total: 0 },
    "PATCH /config": (body: object) =>
      change({ config: { ...state.config, ...body }, missing: without(...Object.keys(body), "queries") }),
    "PUT /cv": () => change({ missing: without("cv") }),
    "POST /llm/chatgpt": () => {
      change({ llm: "ok", config: { ...state.config, llm_model: "gpt-a" }, missing: without("llm_model") });
      return task("chatgpt", { model: "gpt-a" });
    },
    "POST /cv/prefill": READ,
    "PUT /gmail": () => change({ gmail: { address: "sara@gmail.com", saved: true } }),
    "POST /gmail/test": { to: "sara@example.com" },
    "POST /linkedin": () => {
      change({ linkedin: "ok" });
      return task("linkedin", { search: "warning" });
    },
    "PUT /schedule": () => {
      change({ schedule: true });
      return { on: true };
    },
    ...own,
  });
}

test("quick setup from the first page to Home", async () => {
  const calls = server(EMPTY);
  const saved = () => calls.findLast((c) => c.request === "PATCH /config")?.body;
  open();
  await userEvent.click(await screen.findByLabelText(/I understand and accept/));
  await click("Continue");

  await screen.findByText("Step 2 of 10");
  await click("Sign in with ChatGPT");
  await screen.findByText(/Connected, and it answered/);
  await click("Continue");

  // The CV is read without a click, and nothing is saved before "Continue".
  expect(((await screen.findByRole("button", { name: "Continue" })) as HTMLButtonElement).disabled).toBe(true);
  await upload();
  expect((await input("Full name")).value).toBe("Sara Ali");
  screen.getByText("Step 4 of 10");
  expect(calls.filter((c) => c.request === "POST /cv/prefill")).toHaveLength(1);
  screen.getByText("Fields filled from your CV: 2. Please check them.");
  expect(screen.getAllByText("From your CV, please check")).toHaveLength(2);
  await userEvent.type(screen.getByLabelText("Job titles you want"), "، CTO");
  expect(screen.getAllByText("From your CV, please check")).toHaveLength(1);
  expect(calls.filter((c) => c.request === "PATCH /config")).toHaveLength(1);
  await click("Continue");
  expect(saved()).toMatchObject({ name: "Sara Ali", job_titles: ["AI Engineer", "ML Engineer", "CTO"] });

  // Only filled fields are shown.
  expect((await input("Current company")).value).toBe("Nile Labs");
  expect(screen.getAllByText("From your CV, please check")).toHaveLength(2);
  expect(screen.queryByLabelText("Grade")).toBeNull();
  expect(screen.getByText(/Your CV seems to show: Nationality/)).toBeTruthy();
  expect(calls.filter((c) => c.request === "PATCH /config")).toHaveLength(2);
  await click("Continue");
  expect(saved()).toMatchObject({ current_company: "Nile Labs", years_experience: 2 });

  await screen.findByText(/searches LinkedIn only for these phrases/);
  await click("Continue");
  const password = (await screen.findByLabelText("App password")) as HTMLInputElement;
  expect(password.type).toBe("password");
  expect(screen.getByRole("link", { name: /app passwords/ }).getAttribute("href")).toBe(
    "https://myaccount.google.com/apppasswords",
  );
  expect(screen.getByRole("link", { name: "Open 2-Step Verification" }).getAttribute("href")).toBe(
    "https://myaccount.google.com/signinoptions/twosv",
  );
  expect(within(screen.getByRole("main")).getAllByRole("listitem")).toHaveLength(2);
  await userEvent.type(password, "abcd efgh");
  await click("Connect");
  await waitFor(() => expect(password.value).toBe(""));
  await click("Send test email");
  await screen.findByText(/A test email is on its way/);
  await click("Continue");

  await click("Connect LinkedIn");
  await screen.findByText(/Set LinkedIn's language to English/);
  await click("Continue");
  expect(((await screen.findByLabelText(/Ask me before applying/)) as HTMLInputElement).checked).toBe(true);
  await click("Continue");
  await click("Start");
  await screen.findByRole("button", { name: "Run now" });
  expect(calls.some((c) => c.request === "PUT /schedule")).toBe(true);
}, 20_000);

test("an interrupted setup continues where it stopped", async () => {
  server({ ...STATE, gmail: { address: "", saved: false }, linkedin: "" });
  open();
  await screen.findByText("Step 7 of 10");
  await click("Back");
  await screen.findByText("Step 6 of 10");
});

test("a CV that was saved but not reviewed is read on Continue; typed values stay", async () => {
  const calls = server({ ...STATE, config: { ...CONFIG, name: "Sara A.", years_experience: null }, missing: ["years_experience"] });
  open();
  await screen.findByText("Step 3 of 10");
  await screen.findByText(/Your CV is saved/);
  expect(calls.some((c) => c.request === "POST /cv/prefill")).toBe(false);
  await click("Continue");
  expect((await input("Full name")).value).toBe("Sara A.");
  expect(screen.queryByText("From your CV, please check")).toBeNull();
});

test("saved values have no marker, and a deleted one does not come back", async () => {
  const calls = server({ ...STATE, ...NO_CV });
  open();
  await upload();
  await input("Full name");
  await click("Continue");
  await userEvent.clear(await input("Current company"));
  await click("Continue");
  await screen.findByText(/searches LinkedIn only for these phrases/);
  await click("Back");
  await input("Years of experience");
  expect(screen.queryByLabelText("Current company")).toBeNull();
  expect(screen.queryByText("From your CV, please check")).toBeNull();
  await click("Back");
  expect((await input("Full name")).value).toBe("Sara Ali");
  expect(screen.queryByText("From your CV, please check")).toBeNull();
  await click("Back");
  await click("Continue"); // the CV is not read again
  await input("Full name");
  expect(calls.filter((c) => c.request === "POST /cv/prefill")).toHaveLength(1);
});

test("a CV that cannot be read: one more try, then by hand", async () => {
  const calls = server({ ...STATE, ...NO_CV }, { "POST /cv/prefill": FAILED });
  open();
  await upload();
  expect((await screen.findByRole("alert")).textContent).toContain("did not answer");
  await click("Try again");
  await waitFor(() => expect(calls.filter((c) => c.request === "POST /cv/prefill")).toHaveLength(2));
  expect(screen.queryByRole("button", { name: "Try again" })).toBeNull();
  await upload(); // a new file may be tried again
  await screen.findByRole("button", { name: "Try again" });
  await click("Fill in myself");
  expect((await input("Full name")).value).toBe("");
});

test("trying again can work", async () => {
  let tries = 0;
  server({ ...STATE, ...NO_CV }, { "POST /cv/prefill": () => (++tries === 1 ? FAILED : READ) });
  open();
  await upload();
  await click("Try again");
  expect((await input("Full name")).value).toBe("Sara Ali");
});

test("a reload brings back what was read, and a reading that still runs", async () => {
  const state = { ...STATE, ...NO_CV, missing: ["name", "years_experience"] };
  const calls = server(state, { "GET /task": READ });
  const page = open();
  expect((await input("Full name")).value).toBe("Sara Ali");
  expect(calls.some((c) => c.request === "POST /cv/prefill")).toBe(false);
  page.unmount();

  let polls = 0;
  server(state, { "GET /task": () => (++polls < 2 ? { ...READ, state: "running", result: {} } : READ) });
  open();
  await screen.findByText(/Reading your CV…/);
  expect((await screen.findByLabelText("Full name", {}, { timeout: 3000 })) as HTMLInputElement).toHaveProperty("value", "Sara Ali");
});

test("a running step is followed until it ends", async () => {
  let polls = 0;
  const task = { name: "linkedin", state: "running", link: "", result: {}, error: null };
  fakeApi({
    "GET /state": { ...STATE, linkedin: "" },
    "GET /task": () => (++polls < 2 ? null : { ...task, state: "failed", error: { code: "linkedin_closed", value: "" } }),
    "POST /linkedin": task,
  });
  open();
  await waitFor(() => expect(screen.getByRole("button", { name: "Connect LinkedIn" })).toHaveProperty("disabled", false));
  await click("Connect LinkedIn");
  await screen.findByText(/finish any check LinkedIn shows/);
  expect((await screen.findByRole("alert", {}, { timeout: 3000 })).textContent).toContain("window was closed");
});

const settings = {
  "GET /state": STATE,
  "GET /task": null,
};

test("settings: errors are shown at the field, and other edits stay", async () => {
  window.location.hash = "#/settings";
  const calls = fakeApi({
    ...settings,
    "PATCH /config": (body: Record<string, unknown>) =>
      body.email === "x"
        ? refuse(422, { code: "invalid", value: "", fields: ["email"] })
        : { ...STATE, config: { ...CONFIG, ...body } },
  } as Record<string, unknown>);
  open();
  const email = await screen.findByLabelText("Email");
  await userEvent.clear(email);
  await userEvent.type(email, "x");
  await userEvent.type(screen.getByLabelText("Notes to Antar"), "no relocation");
  const save = (title: string) =>
    userEvent.click(
      [...screen.getByText(title).closest("section")!.querySelectorAll("button")].find((b) => b.type === "submit")!,
    );
  await save("About you");
  expect(await screen.findByText("This is not an email address.")).toBeTruthy();
  await userEvent.click(screen.getByLabelText("Tailor my CV to each job"));
  await save("Applying");
  await screen.findByText("Saved");
  expect(calls.at(-1)?.body).toEqual({ ask_before_applying: true, tailor_cv: true, notes: "no relocation" });
  expect((email as HTMLInputElement).value).toBe("x");
});

test("settings: a new CV fills nothing", async () => {
  window.location.hash = "#/settings";
  const calls = fakeApi({ ...settings, "PUT /cv": STATE });
  open();
  await upload();
  await screen.findByText("Saved");
  expect(calls.filter((c) => !c.request.startsWith("GET")).map((c) => c.request)).toEqual(["PUT /cv"]);
  expect(screen.queryByRole("button", { name: /from my CV|Try again|Continue/ })).toBeNull();
});

test("automatic applying needs a confirmation", async () => {
  window.location.hash = "#/settings";
  fakeApi(settings);
  open();
  await userEvent.click(await screen.findByLabelText(/Apply automatically/));
  const save = screen.getByText("Applying").closest("section")!.querySelector<HTMLButtonElement>("button[type=submit]")!;
  expect(save.disabled).toBe(true);
  await userEvent.click(screen.getByLabelText("I understand, apply automatically"));
  expect(save.disabled).toBe(false);
});

test("Claude needs an accepted risk, then the pasted code", async () => {
  window.location.hash = "#/settings";
  const calls = fakeApi({
    ...settings,
    "POST /llm/claude": { url: "https://claude.ai/oauth" },
    "POST /llm/claude/code": { model: "claude-haiku-x" },
  });
  open();
  await userEvent.click(await screen.findByRole("radio", { name: /^Claude subscription/ }));
  const start = screen.getByRole("button", { name: "Sign in with Claude" }) as HTMLButtonElement;
  expect(start.disabled).toBe(true);
  await userEvent.click(screen.getByLabelText("I understand and want to continue"));
  await userEvent.click(start);
  await userEvent.type(await screen.findByLabelText("Code from Claude"), "code#state");
  const connect = screen.getByLabelText("Code from Claude").closest("section")!;
  await userEvent.click([...connect.querySelectorAll("button")].find((b) => b.textContent === "Connect")!);
  await waitFor(() =>
    expect(calls.find((c) => c.request === "POST /llm/claude/code")?.body).toEqual({ code: "code#state" }),
  );
});

test.each([
  ["OpenAI API key", "POST /llm/chatgpt/key", "https://platform.openai.com/api-keys"],
  ["Anthropic API key", "POST /llm/claude/key", "https://platform.claude.com/settings/keys"],
])("%s is sent to its provider", async (name, request, link) => {
  window.location.hash = "#/settings";
  const calls = fakeApi({ ...settings, [request]: { model: "m" } });
  open();
  await userEvent.click(await screen.findByRole("radio", { name: new RegExp(`^${name}`) }));
  expect(screen.getByRole("link", { name: /Create a key/ }).getAttribute("href")).toBe(link);
  await userEvent.type(screen.getByLabelText(name), "sk-1");
  const section = screen.getByLabelText(name).closest("section")!;
  await userEvent.click([...section.querySelectorAll("button")].find((b) => b.textContent === "Connect")!);
  await waitFor(() => expect(calls.find((c) => c.request === request)?.body).toEqual({ key: "sk-1" }));
});

test("a saved key opens on its own choice", async () => {
  window.location.hash = "#/settings";
  fakeApi({ ...settings, "GET /state": { ...STATE, llm_key: true } });
  open();
  expect((await screen.findByRole<HTMLInputElement>("radio", { name: /^OpenAI API key/ })).checked).toBe(true);
});

test("settings show how to uninstall", async () => {
  window.location.hash = "#/settings";
  fakeApi(settings);
  open();
  await click("Show how");
  expect(screen.getByText("antar uninstall")).toBeTruthy();
});
