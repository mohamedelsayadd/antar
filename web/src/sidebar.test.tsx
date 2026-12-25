import { fireEvent, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { expect, test } from "vitest";
import ar from "./ar.json";
import en from "./en.json";
import { fakeApi, goTo, menuLink, open, STATE } from "./testing";

const NONE = { items: [], total: 0 };
const server = () =>
  fakeApi({
    "GET /state": { ...STATE, waiting: 3 },
    "GET /posts?list=waiting&page=1": NONE,
    "GET /posts?list=applied&page=1": NONE,
    "GET /posts?list=link&page=1": NONE,
  });

test.each([
  ["en", en],
  ["ar", ar],
] as const)("every item opens its page: %s", async (language, texts) => {
  server();
  open(language);
  for (const name of ["tab.waiting", "tab.applied", "tab.link", "nav.settings"] as const) {
    await goTo(texts[name]);
    expect(await screen.findByRole("heading", { level: 1, name: texts[name] })).toBeTruthy();
    expect((await menuLink(texts[name])).getAttribute("aria-current")).toBe("page");
  }
  await goTo(texts["nav.home"]);
  await screen.findByRole("button", { name: texts["status.run"] });
  expect(document.querySelectorAll("[aria-current=page]")).toHaveLength(1);
  expect((await menuLink(texts["tab.waiting"])).textContent).toBe(`${texts["tab.waiting"]}3`);
});

test("an unknown address shows Home", async () => {
  window.location.hash = "#/nothing/here";
  server();
  open();
  expect((await menuLink("Home")).getAttribute("aria-current")).toBe("page");
});

test("the menu of a phone closes with Escape and after a choice", async () => {
  server();
  open();
  await menuLink("Home");
  const button = screen.getByRole("button", { name: "Open the menu" });
  const isOpen = () => button.getAttribute("aria-expanded") === "true";
  await userEvent.click(button);
  expect(isOpen()).toBe(true);
  expect(screen.getByRole("main").closest("[inert]")).toBeTruthy();
  expect(document.activeElement).toBe(screen.getByRole("button", { name: "Close the menu" }));
  fireEvent.keyDown(window, { key: "Escape" });
  await waitFor(() => expect(isOpen()).toBe(false));
  expect(document.activeElement).toBe(button);
  expect(screen.getByRole("main").closest("[inert]")).toBeNull();

  await userEvent.click(button);
  await goTo("Applied");
  await waitFor(() => expect(isOpen()).toBe(false));
});

test("setup shows its steps instead of the menu", async () => {
  fakeApi({ "GET /state": { ...STATE, gmail: { address: "", saved: false } } });
  open();
  const steps = within(await screen.findByRole("list", { name: "Setup progress" })).getAllByRole("listitem");
  expect(steps).toHaveLength(10);
  expect(steps.filter((step) => step.getAttribute("aria-current")).map((step) => step.textContent)).toEqual(["7Gmail"]);
  expect(screen.queryByRole("navigation")).toBeNull();
});

test("the theme switch says what it does", async () => {
  server();
  open();
  await menuLink("Home");
  await userEvent.click(screen.getByRole("button", { name: "Dark mode" }));
  expect(document.documentElement.classList.contains("dark")).toBe(true);
  expect(document.cookie).toContain("antar_theme=dark");
  expect(screen.getByRole("button", { name: "Light mode" })).toBeTruthy();
});
