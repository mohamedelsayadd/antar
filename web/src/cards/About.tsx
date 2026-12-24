import { type CardProps, Columns, ConfigForm, ListInput, TextInput, useConfigForm } from "../form";
import { useLanguage } from "../i18n";

export function About(props: CardProps) {
  const { t } = useLanguage();
  const form = useConfigForm(["name", "email", "phone", "city", "country", "job_titles"], props);
  return (
    <ConfigForm form={form} title={t("about.title")} disabled={!!props.onDone && props.state.missing.includes("cv")}>
      <Columns>
        <TextInput form={form} name="name" />
        <TextInput form={form} name="email" type="email" />
        <TextInput form={form} name="phone" type="tel" />
        <TextInput form={form} name="city" />
        <TextInput form={form} name="country" />
      </Columns>
      <ListInput form={form} name="job_titles" hint={t("hint.job_titles")} />
      {props.onDone && props.state.missing.includes("cv") && <p className="text-slate-600">{t("cv.first")}</p>}
    </ConfigForm>
  );
}
