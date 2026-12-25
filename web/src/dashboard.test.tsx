import { screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { expect, test } from "vitest";
import { fakeApi, open, POST, refuse, STATE } from "./testing";

const LIST = "GET /posts?list=waiting&page=1";
const APPROVE = "POST /posts/k1/approve";
const waiting = { "GET /state": STATE, [LIST]: { items: [POST], total: 1 } };
const approve = () => userEvent.click(screen.getByRole("button", { name: "Approve and send" }));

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
  await userEvent.click(await screen.findByRole("tab", { name: "Applied" }));
  expect(await screen.findByText("The sent email")).toBeTruthy();
  expect(screen.queryByRole("textbox")).toBeNull();

  await userEvent.click(screen.getByRole("tab", { name: "Apply yourself" }));
  const apply = await screen.findByRole("link", { name: "Apply here" }); // only one: the second address is not a web page
  expect(apply.getAttribute("href")).toBe("https://lnkd.in/ecJw-pGR");
  expect(apply.getAttribute("target")).toBe("_blank");
  expect(screen.getByRole("link", { name: "Open post" }).getAttribute("href")).toBe(POST.link);
  expect(screen.getAllByText("AI Engineer @ Nile Labs")).toHaveLength(2);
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
  expect((await screen.findByRole("alert")).textContent).toContain("antar ui");
});
