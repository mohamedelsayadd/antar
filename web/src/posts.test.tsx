import { screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, expect, test, vi } from "vitest";
import { CONFIG, fakeApi, goTo, open, POST, refuse, STATE } from "./testing";

const LIST = "GET /posts?list=waiting&page=1";
const APPROVE = "POST /posts/k1/approve";
const waiting = { "GET /state": STATE, [LIST]: { items: [POST], total: 1 } };
const approve = () => userEvent.click(screen.getByRole("button", { name: "Approve and send" }));

beforeEach(() => {
  window.location.hash = "#/waiting";
});

test("edit, blocked by the check, corrected, sent", async () => {
  const calls = fakeApi({
    ...waiting,
    [APPROVE]: ({ body }: { body: string }) =>
      body.includes("9")
        ? refuse(422, { code: "guard", problems: [{ code: "numbers", value: "9" }] })
        : { result: "applied", reason: "" },
  } as Record<string, unknown>);
  open();
  const email = await screen.findByLabelText("Email");
  await userEvent.type(email, " 9 years");
  await approve();
  expect((await screen.findByRole("alert")).textContent).toContain("Numbers that are not in your profile or CV: 9");
  expect((email as HTMLTextAreaElement).value).toBe("Hello 9 years"); // the edits stay

  await userEvent.clear(email);
  await userEvent.type(email, "Hello again");
  await approve();
  expect(await screen.findByText("Sent.")).toBeTruthy();
  expect(calls.filter((c) => c.request === APPROVE).at(-1)?.body).toEqual({
    subject: "AI Engineer",
    body: "Hello again",
  });
  await waitFor(() => expect(calls.filter((c) => c.request === "GET /state")).toHaveLength(2)); // new count
});

test("reject", async () => {
  const calls = fakeApi({ ...waiting, "POST /posts/k1/reject": { result: "skipped" } });
  open();
  await userEvent.click(await screen.findByRole("button", { name: "Reject" }));
  expect(await screen.findByText("Rejected. It will not be sent.")).toBeTruthy();
  expect(calls.some((c) => c.request === APPROVE)).toBe(false);
});

test.each([
  [{ result: "queued", reason: "daily limit" }, "Approved. Queued, daily limit reached."],
  [{ result: "queued", reason: "Gmail connection failed" }, /Gmail is not available/],
  [{ result: "failed", reason: "delivery unknown" }, /may not have arrived/],
  [{ result: "skipped", reason: "already applied" }, /already applied to this address/],
  [refuse(409, { code: "busy", value: "" }), /Try again in a moment/],
])("approval result %#", async (answer, text) => {
  fakeApi({ ...waiting, [APPROVE]: answer });
  open();
  await screen.findByLabelText("Email");
  await approve();
  expect(await screen.findByText(text)).toBeTruthy();
});

test("applied and apply-yourself lists", async () => {
  const applied = { ...POST, approval: "approved", sent_at: "2026-12-24T10:00:00+00:00", body: "The sent email" };
  const link = { ...POST, reason: "Remote. Apply through their form.", apply_url: "https://lnkd.in/ecJw-pGR" };
  const unsafe = { ...POST, key: "k2", reason: "no decision", link: "javascript:alert(1)", apply_url: "javascript:alert(1)" };
  fakeApi({
    ...waiting,
    "GET /posts?list=applied&page=1": { items: [applied], total: 1 },
    "GET /posts?list=link&page=1": { items: [link, unsafe], total: 45 },
    "GET /posts?list=link&page=2": { items: [], total: 45 },
  });
  open();
  await goTo("Applied");
  expect(await screen.findByText("The sent email")).toBeTruthy();
  expect(screen.queryByRole("textbox")).toBeNull();

  await goTo("Apply yourself");
  const apply = await screen.findByRole("link", { name: "Apply here" }); // only one: the second address is not a web page
  expect(apply.getAttribute("href")).toBe("https://lnkd.in/ecJw-pGR");
  expect(apply.getAttribute("target")).toBe("_blank");
  expect(screen.getByRole("link", { name: "Open post" }).getAttribute("href")).toBe(POST.link);
  expect(screen.getAllByRole("heading", { level: 2, name: "AI Engineer" })).toHaveLength(2);
  expect(screen.getAllByText("Nile Labs")).toHaveLength(2);
  expect(screen.getByText("Remote. Apply through their form.")).toBeTruthy();
  expect(screen.getByText("Antar could not decide")).toBeTruthy();
  expect(screen.getAllByText(POST.text)[0].closest("details")?.open).toBe(false);
  await userEvent.click(screen.getByRole("button", { name: "Next" }));
  expect(await screen.findByText("Page 2 of 3")).toBeTruthy();
});

test("a queued email cannot be edited", async () => {
  fakeApi({ ...waiting, [LIST]: { items: [{ ...POST, approval: "approved", reason: "daily limit" }], total: 1 } });
  open();
  expect(await screen.findByText("Approved. Queued, daily limit reached.")).toBeTruthy();
  expect(screen.queryByRole("button", { name: "Approve and send" })).toBeNull();
});

test("a page without a session says what to do", async () => {
  fakeApi({ "GET /state": refuse(401, { code: "no_session", value: "" }) });
  open();
  expect((await screen.findByRole("alert")).textContent).toContain("open Antar again with its icon");
});

const CV = "/api/posts/k1/cv";
const tailoring = { ...STATE, config: { ...CONFIG, tailor_cv: true } };

test.each([false, true])("view the tailored CV and choose what is sent, original: %s", async (original) => {
  const calls = fakeApi({
    "GET /state": tailoring,
    [LIST]: { items: [{ ...POST, cv: "tailored" }], total: 1 },
    [APPROVE]: { result: "applied", reason: "" },
  });
  open();
  const view = await screen.findByRole("link", { name: "View CV" });
  expect([view.getAttribute("href"), view.getAttribute("target")]).toEqual([CV, "_blank"]);
  if (original) await userEvent.click(screen.getByLabelText("Send my original CV instead"));
  await approve();
  await screen.findByText("Sent.");
  expect(calls.find((c) => c.request === APPROVE)?.body).toMatchObject({ original_cv: original });
});

test("a failed tailoring is said and leaves nothing to choose", async () => {
  fakeApi({ "GET /state": tailoring, [LIST]: { items: [{ ...POST, cv: "fallback" }], total: 1 } });
  open();
  expect(await screen.findByText(/your original CV will be attached/)).toBeTruthy();
  expect(screen.queryByLabelText("Send my original CV instead")).toBeNull();
});

test("the CV for a job is written on the first click, then only downloaded", async () => {
  const downloads: string[] = [];
  const click = vi.spyOn(HTMLAnchorElement.prototype, "click").mockImplementation(function (this: HTMLAnchorElement) {
    downloads.push(this.getAttribute("href")!);
  });
  const task = { name: "cv-k1", state: "running", link: "", result: {}, error: null };
  let polls = 0;
  const calls = fakeApi({
    ...waiting,
    "GET /state": tailoring,
    "GET /posts?list=link&page=1": { items: [POST, { ...POST, key: "k2", cv: "tailored" }], total: 2 },
    "GET /task": () => (polls++ === 0 ? null : { ...task, state: "done" }),
    "POST /posts/k1/cv": task,
  });
  open();
  await goTo("Apply yourself");
  const ready = await screen.findByRole("link", { name: "Download CV for this job" }); // k2 is there already
  expect(ready.getAttribute("href")).toBe("/api/posts/k2/cv");
  await userEvent.click(screen.getByRole("button", { name: "Download CV for this job" }));
  expect(await screen.findByText(/Antar is writing your CV/)).toBeTruthy();
  await waitFor(() => expect(downloads).toEqual([CV]), { timeout: 3000 });
  expect(screen.getAllByRole("link", { name: "Download CV for this job" })).toHaveLength(2);
  expect(calls.filter((c) => c.request === "POST /posts/k1/cv")).toHaveLength(1);
  click.mockRestore();
});

test("a CV that could not be written says what to do", async () => {
  fakeApi({
    ...waiting,
    "GET /state": tailoring,
    "GET /posts?list=link&page=1": { items: [POST], total: 1 },
    "GET /task": null,
    "POST /posts/k1/cv": { name: "cv-k1", state: "failed", link: "", result: {}, error: { code: "tailor_failed", value: "" } },
  });
  open();
  await goTo("Apply yourself");
  await userEvent.click(await screen.findByRole("button", { name: "Download CV for this job" }));
  expect(await screen.findByText(/apply with your original CV/)).toBeTruthy();
});

test("the CV that was sent can be downloaded, and without tailoring nothing is shown", async () => {
  const sent = { ...POST, sent_at: "2026-12-24T10:00:00+00:00", cv: "fallback" };
  fakeApi({
    ...waiting,
    "GET /posts?list=applied&page=1": { items: [sent, { ...sent, key: "k2", cv: "" }], total: 2 },
    "GET /posts?list=link&page=1": { items: [POST], total: 1 },
  });
  open();
  await screen.findByLabelText("Email");
  expect(screen.queryByText("View CV")).toBeNull();
  await goTo("Applied");
  expect((await screen.findByRole("link", { name: "Download the CV that was sent" })).getAttribute("href")).toBe(CV);
  expect(screen.getByText("This is your original CV.")).toBeTruthy();
  await goTo("Apply yourself");
  await screen.findByText("Show the job post");
  expect(screen.queryByText("Download CV for this job")).toBeNull();
});

test("grey shapes stand for a list that is loading", async () => {
  let show = () => {};
  const loaded = new Promise<Response>((resolve) => {
    show = () => resolve(new Response(JSON.stringify({ items: [], total: 0 })));
  });
  fakeApi({ ...waiting, [LIST]: () => loaded });
  open();
  await goTo("Waiting for approval");
  expect(screen.getByText("Loading…")).toBeTruthy();
  show();
  expect(await screen.findByText(/^Nothing is waiting for you/)).toBeTruthy();
  expect(screen.queryByText("Loading…")).toBeNull();
});
