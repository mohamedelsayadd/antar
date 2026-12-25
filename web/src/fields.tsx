import { type ButtonHTMLAttributes, type InputHTMLAttributes, type ReactNode, useId, useState } from "react";
import { ApiError } from "./api";
import { useLanguage } from "./i18n";

const INPUT = "mt-1 w-full rounded-lg border bg-white px-3 py-2 disabled:bg-slate-100";

const BUTTON = "rounded-lg px-4 py-2 font-medium disabled:opacity-50";
const LOOKS = {
  primary: "bg-brand text-white hover:bg-brand/90",
  plain: "border border-slate-300 bg-white hover:bg-slate-50",
  danger: "border border-red-300 bg-white text-red-700 hover:bg-red-50",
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
    <a href={href} {...target} className={`inline-block ${BUTTON} ${LOOKS[look]}`}>
      {children}
    </a>
  );
}

export function Card({ title, children }: { title?: ReactNode; children: ReactNode }) {
  return (
    <section className="space-y-4 rounded-2xl bg-white p-5 shadow-sm sm:p-6">
      {title && <h2 className="text-lg font-semibold">{title}</h2>}
      {children}
    </section>
  );
}

export function Notice({ look = "info", children }: { look?: "info" | "good" | "warning" | "bad"; children: ReactNode }) {
  const looks = {
    info: "border-slate-300 bg-slate-50",
    good: "border-emerald-300 bg-emerald-50 text-emerald-900",
    warning: "border-amber-300 bg-amber-50 text-amber-950",
    bad: "border-red-300 bg-red-50 text-red-900",
  };
  return (
    <div role={look === "bad" ? "alert" : "status"} className={`rounded-lg border px-4 py-3 ${looks[look]}`}>
      {children}
    </div>
  );
}

type FieldProps = { label: string; hint?: string; error?: string; multiline?: boolean };

export function Field({
  label,
  hint,
  error,
  multiline,
  ...props
}: FieldProps & InputHTMLAttributes<HTMLInputElement & HTMLTextAreaElement>) {
  const id = useId();
  const shared = {
    id,
    dir: "auto",
    "aria-invalid": !!error,
    "aria-describedby": hint || error ? `${id}-note` : undefined,
    className: `${INPUT} ${error ? "border-red-500" : "border-slate-300"}`,
    ...props,
  };
  return (
    <div>
      <label htmlFor={id} className="text-sm font-medium">
        {label}
      </label>
      {multiline ? <textarea rows={8} {...shared} /> : <input {...shared} />}
      {(error || hint) && (
        <p id={`${id}-note`} className={`mt-1 text-sm ${error ? "text-red-700" : "text-slate-600"}`}>
          {error || hint}
        </p>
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

export function ErrorNote({ error }: { error: { code: string; value: string } | null }) {
  const { t, fromCode } = useLanguage();
  if (!error) return null;
  return <Notice look="bad">{fromCode("error", error.code, error.value) ?? t("error.failed")}</Notice>;
}
