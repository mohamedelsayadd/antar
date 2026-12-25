import { Notice } from "../fields";
import { type CardProps, Columns, ConfigForm, NumberInput, TextInput, useConfigForm } from "../form";
import { type Key, useLanguage } from "../i18n";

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

/** The profile fields besides those in About. Quick Setup shows only the ones that have a value. */
export function Details({ full = true, ...props }: CardProps & { full?: boolean }) {
  const { t } = useLanguage();
  const { state, found } = props;
  const form = useConfigForm(FIELDS, props);
  const names = FIELDS.filter(
    (name) => full || name === "years_experience" || state.config[name] || found?.fields[name],
  );
  return (
    <ConfigForm form={form} title={t("details.title")}>
      {!!found?.private.length && (
        <Notice look="warning">
          {t("details.private", {
            fields: found.private.map((name) => t(`field.${name}` as Key)).join(t("list.separator")),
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
      {full && <p className="text-sm text-muted">{t("details.privacy")}</p>}
    </ConfigForm>
  );
}
