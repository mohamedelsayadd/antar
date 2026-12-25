import { type FormEvent, type ReactNode, useEffect, useState } from "react";
import { api, type Config, type State } from "./api";
import { Button, Card, ErrorNote, Field, useAction } from "./fields";
import { type Key, useLanguage } from "./i18n";

/** Every setup card gets these. With onDone it is a setup step, without it a section of the settings page. */
export type CardProps = { state: State; onState: (state: State) => void; onDone?: () => void };
type Name = keyof Config;

const isEmpty = (value: unknown) => value === "" || value === null || (Array.isArray(value) && value.length === 0);
const isSame = (a: unknown, b: unknown) => JSON.stringify(a) === JSON.stringify(b);

/** Edits some config fields and saves them together. */
export function useConfigForm(names: readonly Name[], { state, onState, onDone }: CardProps) {
  const { t } = useLanguage();
  const saved = Object.fromEntries(names.map((name) => [name, state.config[name]])) as Partial<Config>;
  const [values, setValues] = useState(saved);
  const [isSaved, setIsSaved] = useState(false);
  const { busy, error, run } = useAction();
  // Follow what the server stored, but keep edits here while another card is saved.
  useEffect(() => setValues(saved), [JSON.stringify(saved)]);

  function set(changes: Partial<Config>) {
    setIsSaved(false);
    setValues((old) => ({ ...old, ...changes }));
  }

  function submit(event: FormEvent) {
    event.preventDefault();
    const { queries, ...rest } = values;
    // Untouched searches are left out, so that generated ones can follow new job titles or countries.
    const changes = queries && !isSame(queries, saved.queries) ? values : rest;
    run(async () => {
      onState(await api<State>("PATCH", "/config", changes));
      setIsSaved(true);
      onDone?.();
    });
  }

  function problem(name: Name): string | undefined {
    if (!error?.fields.includes(name)) return undefined;
    return isEmpty(values[name]) ? t("invalid.empty") : t(INVALID[name] ?? "invalid.other");
  }

  return { values, set, submit, problem, busy, error, isSaved: isSaved && isSame(values, saved), isStep: !!onDone };
}

const INVALID: Partial<Record<Name, Key>> = {
  email: "invalid.email",
  phone: "invalid.phone",
  years_experience: "invalid.years",
  active_hours: "invalid.hours",
  queries: "invalid.queries",
};

type Form = ReturnType<typeof useConfigForm>;

export function ConfigForm({
  form,
  title,
  disabled,
  children,
}: {
  form: Form;
  title: string;
  disabled?: boolean;
  children: ReactNode;
}) {
  const { t } = useLanguage();
  return (
    <Card title={title}>
      <form noValidate onSubmit={form.submit} className="space-y-4">
        {children}
        <ErrorNote error={form.error} />
        <div className="flex items-center gap-3">
          <Button type="submit" disabled={form.busy || disabled}>
            {t(form.busy ? "action.working" : form.isStep ? "action.continue" : "action.save")}
          </Button>
          {form.isSaved && !form.isStep && <span role="status">{t("action.saved")}</span>}
        </div>
      </form>
    </Card>
  );
}

/** Inputs side by side where there is room. */
export function Columns({ children }: { children: ReactNode }) {
  return <div className="grid gap-4 sm:grid-cols-2">{children}</div>;
}

type InputProps = { form: Form; name: Name; hint?: string };

export function TextInput({ form, name, type, hint }: InputProps & { type?: "date" | "time" | "email" | "tel" }) {
  const { t } = useLanguage();
  return (
    <Field
      type={type}
      label={t(`field.${name}` as Key)}
      hint={hint}
      error={form.problem(name)}
      value={form.values[name] as string}
      onChange={(e) => form.set({ [name]: e.target.value })}
    />
  );
}

export function NumberInput({ form, name, hint, step }: InputProps & { step?: string }) {
  const { t } = useLanguage();
  return (
    <Field
      type="number"
      min={0}
      step={step}
      label={t(`field.${name}` as Key)}
      hint={hint}
      error={form.problem(name)}
      value={(form.values[name] as number | null) ?? ""}
      onChange={(e) => form.set({ [name]: e.target.value === "" ? null : Number(e.target.value) })}
    />
  );
}

/** A list typed as text: separated by commas, or one item per line. */
export function ListInput({ form, name, hint, lines }: InputProps & { lines?: boolean }) {
  const { t } = useLanguage();
  const value = form.values[name] as string[];
  const parse = (text: string) =>
    text
      .split(lines ? "\n" : /[,،\n]/)
      .map((item) => item.trim())
      .filter(Boolean);
  const [text, setText] = useState("");
  const shown = isSame(parse(text), value) ? text : value.join(lines ? "\n" : ", ");
  return (
    <Field
      multiline={lines}
      label={t(`field.${name}` as Key)}
      hint={hint}
      error={form.problem(name)}
      value={shown}
      onChange={(e) => {
        setText(e.target.value);
        form.set({ [name]: parse(e.target.value) });
      }}
    />
  );
}

export function Check({
  label,
  checked,
  onChange,
}: {
  label: string;
  checked: boolean;
  onChange: (checked: boolean) => void;
}) {
  return (
    <label className="flex items-start gap-3">
      <input
        type="checkbox"
        className="mt-1 size-5 shrink-0 accent-brand"
        checked={checked}
        onChange={(e) => onChange(e.target.checked)}
      />
      <span>{label}</span>
    </label>
  );
}

export function Choice<T extends string>({
  label,
  options,
  value,
  onChange,
}: {
  label: string;
  options: { value: T; label: string; hint?: string }[];
  value: T;
  onChange: (value: T) => void;
}) {
  return (
    <fieldset className="space-y-2">
      <legend className="mb-2 font-medium">{label}</legend>
      {options.map((option) => (
        <label
          key={option.value}
          className={`flex cursor-pointer items-start gap-3 rounded-lg border p-3 ${
            option.value === value ? "border-brand bg-brand/5" : "border-slate-300"
          }`}
        >
          <input
            type="radio"
            name={label}
            className="mt-1 size-4 shrink-0 accent-brand"
            checked={option.value === value}
            onChange={() => onChange(option.value)}
          />
          <span>
            <span className="font-medium">{option.label}</span>
            {option.hint && <span className="block text-sm text-slate-600">{option.hint}</span>}
          </span>
        </label>
      ))}
    </fieldset>
  );
}

/** The button of a setup step that has nothing to save itself. */
export function Continue({ onDone, disabled }: { onDone?: () => void; disabled: boolean }) {
  const { t } = useLanguage();
  if (!onDone) return null;
  return (
    <div>
      <Button onClick={onDone} disabled={disabled}>
        {t("action.continue")}
      </Button>
    </div>
  );
}
