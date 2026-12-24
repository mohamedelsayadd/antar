import { useEffect, useState } from "react";
import type { Config } from "../api";
import { Button, ErrorNote, Notice } from "../fields";
import { type CardProps, Columns, ConfigForm, NumberInput, TextInput, useConfigForm } from "../form";
import { type Key, useLanguage } from "../i18n";
import { useTask } from "../task";

const FIELDS = [
  "address",
  "nationality",
  "date_of_birth",
  "institute",
  "major",
  "education_start",
  "education_end",
  "graduation_year",
  "grade",
  "gpa",
  "current_company",
  "current_title",
  "current_start",
  "years_experience",
] as const;
type Found = { fields: Partial<Config>; private: string[] };

const isEmpty = (value: unknown) => value === "" || value === null;

/** The profile fields that can come from the CV. Quick Setup shows only what the CV filled. */
export function Details({ full = true, ...props }: CardProps & { full?: boolean }) {
  const { t } = useLanguage();
  const { config } = props.state;
  const form = useConfigForm(FIELDS, props);
  const [shown, setShown] = useState(FIELDS.filter((name) => !isEmpty(config[name])));
  const reading = useTask<Found>("prefill", "/cv/prefill", ({ fields }) => {
    // What the user typed stays.
    form.set(Object.fromEntries(FIELDS.filter((n) => isEmpty(form.values[n])).map((n) => [n, fields[n]])));
    setShown(FIELDS.filter((name) => !isEmpty(form.values[name]) || !isEmpty(fields[name])));
  });
  useEffect(() => {
    if (props.onDone && FIELDS.every((name) => isEmpty(config[name]))) reading.start();
  }, []);

  const names = FIELDS.filter((name) => full || name === "years_experience" || shown.includes(name));
  return (
    <ConfigForm form={form} title={t("details.title")} disabled={reading.running}>
      {reading.running ? (
        <Notice>{t("details.reading")}</Notice>
      ) : (
        <Button look="plain" onClick={reading.start} disabled={props.state.missing.includes("cv")}>
          {t("details.read")}
        </Button>
      )}
      <ErrorNote error={reading.error} />
      {reading.error && <p>{t("details.type")}</p>}
      {reading.result && <Notice look="good">{t("details.check")}</Notice>}
      {!!reading.result?.private.length && (
        <Notice look="warning">
          {t("details.private", {
            fields: reading.result.private.map((name) => t(`field.${name}` as Key)).join(t("list.separator")),
          })}
        </Notice>
      )}
      <Columns>
        {names.map((name) =>
          name === "years_experience" ? (
            <NumberInput key={name} form={form} name={name} step="0.5" hint={t("hint.years")} />
          ) : (
            <TextInput key={name} form={form} name={name} type={name === "date_of_birth" ? "date" : undefined} />
          ),
        )}
      </Columns>
      {full && <p className="text-sm text-slate-600">{t("details.privacy")}</p>}
    </ConfigForm>
  );
}
