import { type ButtonHTMLAttributes, type InputHTMLAttributes, type ReactNode, useId, useState } from "react";
import { ApiError } from "./api";
import { useLanguage } from "./i18n";
import { Icon, type IconName } from "./icons";

export const INPUT =
  "mt-1.5 w-full rounded-lg border bg-surface px-3 py-2 text-base sm:text-sm disabled:bg-subtle disabled:text-muted";

const BUTTON =
  "inline-flex items-center justify-center gap-2 rounded-lg px-4 py-2 text-sm font-medium transition-colors disabled:opacity-50";
const LOOKS = {
  primary: "border border-transparent bg-primary text-on-primary not-disabled:hover:bg-primary-hover",
  plain: "border border-line bg-surface shadow-card not-disabled:hover:bg-subtle",
  accent: "border border-transparent bg-badge text-on-badge not-disabled:hover:bg-badge/90",
  danger: "border border-line bg-surface text-bad not-disabled:hover:bg-bad-bg",
};
type Look = keyof typeof LOOKS;

export function Button({ look = "primary", ...props }: ButtonHTMLAttributes<HTMLButtonElement> & { look?: Look }) {
  return <button type="button" className={`${BUTTON} ${LOOKS[look]}`} {...props} />;
}

type LinkProps = { look?: Look; href: string; download?: boolean; children: ReactNode };

/** Opens an address in a new tab, or downloads it. */
export function ButtonLink({ look = "primary", href, download, children }: LinkProps) {
  const target = download ? { download: "" } : { target: "_blank", rel: "noopener noreferrer" };
  return (
    <a href={href} {...target} className={`${BUTTON} ${LOOKS[look]}`}>
      {children}
      <Icon name={download ? "download" : "link"} className="size-4" />
    </a>
  );
}

/** Rows under each other; buttons keep their own width. */
export const COLUMN = "flex flex-col gap-5 *:min-w-0 [&>button]:self-start";

type CardProps = { title?: ReactNode; note?: ReactNode; aside?: ReactNode; children: ReactNode };

export function Card({ title, note, aside, children }: CardProps) {
  return (
    <section className={`${COLUMN} rounded-xl border border-line bg-surface p-5 text-sm shadow-card md:p-6`}>
      {title && (
        <header className="flex flex-wrap items-start justify-between gap-x-6 gap-y-2">
          <div className="min-w-0 sm:flex-1">
            <h2 className="text-lg font-semibold text-pretty">{title}</h2>
            {note && <p className="mt-0.5 text-muted">{note}</p>}
          </div>
          {aside}
        </header>
      )}
      {children}
    </section>
  );
}

const NOTICES: Record<"info" | "good" | "warning" | "bad", { icon: IconName; box: string; mark: string }> = {
  info: { icon: "info", box: "border-line bg-subtle", mark: "text-muted" },
  good: { icon: "check", box: "border-good/25 bg-good-bg", mark: "text-good" },
  warning: { icon: "warning", box: "border-warn/25 bg-warn-bg", mark: "text-warn" },
  bad: { icon: "warning", box: "border-bad/25 bg-bad-bg", mark: "text-bad" },
};

export function Notice({ look = "info", children }: { look?: keyof typeof NOTICES; children: ReactNode }) {
  const { icon, box, mark } = NOTICES[look];
  return (
    <div role={look === "bad" ? "alert" : "status"} className={`flex gap-3 rounded-lg border px-4 py-3 text-sm ${box}`}>
      <Icon name={icon} className={`size-5 ${mark}`} />
      <div className="min-w-0 grow">{children}</div>
    </div>
  );
}

type FieldProps = { label: string; hint?: string; mark?: string | false; error?: string; multiline?: boolean };

export function Field({
  label,
  hint,
  mark,
  error,
  multiline,
  ...props
}: FieldProps & InputHTMLAttributes<HTMLInputElement & HTMLTextAreaElement>) {
  const id = useId();
  const shared = {
    id,
    dir: "auto",
    "aria-invalid": !!error,
    "aria-describedby": hint || mark || error ? `${id}-note` : undefined,
    className: `${INPUT} ${multiline ? "field-sizing-content max-h-128 min-h-24 leading-relaxed" : ""} ${error ? "border-bad" : "border-control/60 hover:border-control"}`,
    ...props,
  };
  return (
    <div>
      <label htmlFor={id} className="text-sm font-medium">
        {label}
      </label>
      {multiline ? <textarea rows={4} {...shared} /> : <input {...shared} />}
      {(error || hint || mark) && (
        <div id={`${id}-note`} className="mt-1 text-sm">
          {mark && <p className="text-warn">{mark}</p>}
          {(error || hint) && <p className={error ? "text-bad" : "text-muted"}>{error || hint}</p>}
        </div>
      )}
    </div>
  );
}

/** Runs one request at a time and keeps its error for display. */
export function useAction() {
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<ApiError | null>(null);
  async function run(work: () => Promise<void>) {
    setBusy(true);
    setError(null);
    try {
      await work();
    } catch (e) {
      setError(e instanceof ApiError ? e : new ApiError("failed"));
    } finally {
      setBusy(false);
    }
  }
  return { busy, error, run };
}

type Problem = { code: string; value: string };

export function useErrorText() {
  const { t, fromCode } = useLanguage();
  return ({ code, value }: Problem) => fromCode("error", code, value) ?? t("error.failed");
}

export function ErrorNote({ error }: { error: Problem | null }) {
  const errorText = useErrorText();
  return error && <Notice look="bad">{errorText(error)}</Notice>;
}
