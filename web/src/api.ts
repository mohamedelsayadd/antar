export type Config = {
  name: string;
  email: string;
  phone: string;
  city: string;
  country: string;
  address: string;
  nationality: string;
  date_of_birth: string;
  institute: string;
  major: string;
  education_start: string;
  education_end: string;
  graduation_year: string;
  grade: string;
  gpa: string;
  current_company: string;
  current_title: string;
  current_start: string;
  years_experience: number | null;
  current_salary: string;
  expected_salary: string;
  job_titles: string[];
  countries: string[];
  remote: boolean;
  excluded_countries: string[];
  queries: string[];
  max_queries: number;
  max_pages: number;
  max_emails_per_day: number;
  active_hours: number[];
  report_time: string;
  llm_provider: "chatgpt" | "claude";
  llm_model: string;
  accepted_risks: boolean;
  ask_before_applying: boolean;
  tailor_cv: boolean;
  notes: string;
};

export type State = {
  version: string;
  config: Config;
  missing: string[];
  llm: string;
  linkedin: string;
  cooldown_until: string;
  gmail: { address: string; saved: boolean };
  llm_key: boolean;
  schedule: boolean;
  waiting: number;
};

export type Status = {
  running: boolean;
  last_run: string;
  last_result: { counts: Record<string, number>; warnings: number } | null;
  next_run: string;
  schedule: boolean;
  cooldown_until: string;
};

/** `date` is a local day such as 2026-12-25. */
export type Day = { date: string; applied: number; link: number; skipped: number };
export type Stats = { days: Day[]; applied_week: number; waiting: number; link: number };

export type Update = { current: string; latest: string; available: boolean; failed: boolean };

/** What the CV says about fields that were empty. Nothing is saved before the user confirms it. */
export type Found = { fields: Partial<Config>; private: string[] };

/** An object, so that tests can replace it. */
export const page = { reload: () => window.location.reload() };

export type Post = {
  key: string;
  company: string;
  role: string;
  author: string;
  text: string;
  link: string;
  apply_url: string;
  to: string;
  subject: string;
  body: string;
  reason: string;
  approval: "" | "waiting" | "approved";
  sent_at: string | null;
  expires_at: string | null;
  /** Which CV is sent or was made; empty if there is none to show. */
  cv: "" | "tailored" | "original" | "fallback";
};

export type ListName = "waiting" | "applied" | "link";
export type Decision = { result: "applied" | "queued" | "failed" | "skipped"; reason: string };
export type Problem = { code: string; value: string };

export class ApiError extends Error {
  constructor(
    readonly code: string,
    readonly value = "",
    readonly fields: string[] = [],
    readonly problems: Problem[] = [],
  ) {
    super(code);
  }
}

export async function api<T>(method: string, path: string, body?: unknown): Promise<T> {
  const isFile = body instanceof Blob;
  let response: Response;
  try {
    response = await fetch(`/api${path}`, {
      method,
      headers: body === undefined ? {} : { "Content-Type": isFile ? "application/pdf" : "application/json" },
      body: body === undefined ? undefined : isFile ? body : JSON.stringify(body),
    });
  } catch {
    throw new ApiError("offline");
  }
  const data = await response.json().catch(() => ({}));
  if (!response.ok) throw new ApiError(data.code ?? "failed", data.value, data.fields, data.problems);
  return data as T;
}
