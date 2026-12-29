import { render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { vi } from "vitest";
import type { Config, Post, State, Stats, Status, Update } from "./api";
import { App } from "./App";
import { LanguageProvider } from "./i18n";

export const CONFIG: Config = {
  name: "Sara Ali", email: "sara@example.com", phone: "+201000000000", city: "Cairo", country: "Egypt",
  address: "", nationality: "", date_of_birth: "", institute: "", major: "", education_start: "", education_end: "",
  graduation_year: "", grade: "", gpa: "", current_company: "", current_title: "", current_start: "",
  years_experience: 2, current_salary: "", expected_salary: "", job_titles: ["AI Engineer"], countries: ["Egypt"],
  remote: true, excluded_countries: [], queries: ['hiring "AI Engineer"'], max_queries: 5, max_pages: 2,
  max_emails_per_day: 15, active_hours: [8, 23], report_time: "23:30", llm_provider: "chatgpt",
  llm_model: "gpt-a", accepted_risks: true, ask_before_applying: true, tailor_cv: false, notes: "",
};

export const STATE: State = {
  version: "0.3.0", config: CONFIG, missing: [], llm: "ok", linkedin: "ok", cooldown_until: "",
  gmail: { address: "sara@gmail.com", saved: true }, llm_key: false, schedule: true, waiting: 1,
};

export const STATUS: Status = {
  running: false, last_run: "", last_result: null, next_run: "", schedule: true, cooldown_until: "",
};

const UPDATE: Update = { current: "0.3.0", latest: "", available: false, failed: false };

const NOTHING = Array.from({ length: 7 }, (_, n) => ({ date: `2026-12-${19 + n}`, applied: 0, link: 0, skipped: 0 }));
export const STATS: Stats = { days: NOTHING, applied_week: 0, waiting: 1, link: 0 };

/** What every page asks for by itself. */
const DEFAULTS = { "GET /stats?days=7": STATS, "GET /status": STATUS, "GET /update": UPDATE, "GET /task": null };

export const POST: Post = {
  key: "k1", company: "Nile Labs", role: "AI Engineer", author: "Mona", text: "We are hiring. hr@x.com",
  link: "https://www.linkedin.com/posts/x", apply_url: "", to: "hr@x.com", subject: "AI Engineer", body: "Hello",
  reason: "Same stack", approval: "waiting", sent_at: null, expires_at: "2026-12-27T10:00:00+00:00", cv: "",
};

type Answer = unknown | ((body: unknown) => unknown);
export const refuse = (status: number, error: object) => new Response(JSON.stringify(error), { status });

/** Answers requests by "METHOD /path"; returns the requests that were made. */
export function fakeApi(own: Record<string, Answer>) {
  const answers: Record<string, Answer> = { ...DEFAULTS, ...own };
  const calls: { request: string; body: unknown }[] = [];
  vi.stubGlobal("fetch", async (url: string, options: RequestInit) => {
    const request = `${options.method} ${url.replace(/^\/api/, "")}`;
    const body = typeof options.body === "string" ? JSON.parse(options.body) : options.body;
    calls.push({ request, body });
    if (!(request in answers)) throw new Error(`Unexpected request: ${request}`);
    const answer = answers[request];
    const result = typeof answer === "function" ? await answer(body) : answer;
    return result instanceof Response ? result : new Response(JSON.stringify(result));
  });
  return calls;
}

export function open(language: "en" | "ar" = "en") {
  document.cookie = `antar_lang=${language}; path=/`;
  return render(
    <LanguageProvider>
      <App />
    </LanguageProvider>,
  );
}

const menu = () => screen.findByRole("navigation", { name: /^(Main menu|القائمة الرئيسية)$/ });
export const menuLink = async (name: string) => within(await menu()).getByRole("link", { name: new RegExp(`^${name}`) });
export const goTo = async (name: string) => userEvent.click(await menuLink(name));
