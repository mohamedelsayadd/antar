import { screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { expect, test } from "vitest";
import ar from "./ar.json";
import en from "./en.json";
import { savedLanguage } from "./i18n";
import { fakeApi, open, POST, STATE } from "./testing";

const placeholders = (text: string) => (text.match(/\{\w+\}/g) ?? []).sort();

test("every text exists in both languages with the same placeholders", () => {
  expect(Object.keys(ar).sort()).toEqual(Object.keys(en).sort());
  for (const [key, text] of Object.entries(en)) {
    const translated = ar[key as keyof typeof ar];
    expect(text.trim() && translated.trim(), key).toBeTruthy();
    expect(placeholders(translated), key).toEqual(placeholders(text));
    expect(translated, key).toMatch(/[\u0600-\u06ff]/);
  }
});

test("switching the language turns the page and is remembered", async () => {
  window.location.hash = "#/waiting";
  fakeApi({ "GET /state": STATE, "GET /posts?list=waiting&page=1": { items: [POST], total: 1 } });
  const page = open("en");
  await screen.findByLabelText("Email");
  await userEvent.click(screen.getByRole("button", { name: "العربية" }));
  expect(document.documentElement.dir).toBe("rtl");
  expect(document.documentElement.lang).toBe("ar");
  expect(await screen.findByRole("button", { name: ar["action.approve"] })).toBeTruthy();
  expect(document.cookie).toContain("antar_lang=ar");
  page.unmount();
  expect(savedLanguage()).toBe("ar");
});
