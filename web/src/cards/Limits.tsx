import { Field } from "../fields";
import { type CardProps, Check, Columns, ConfigForm, NumberInput, TextInput, useConfigForm } from "../form";
import { useLanguage } from "../i18n";

export function Limits(props: CardProps) {
  const { t } = useLanguage();
  const form = useConfigForm(["max_emails_per_day", "max_pages", "active_hours", "report_time", "headless"], props);
  const [first, last] = form.values.active_hours!;
  const hour = (label: string, value: number, change: (hour: number) => number[]) => (
    <Field
      type="number"
      min={0}
      max={23}
      label={label}
      error={form.problem("active_hours")}
      value={value}
      onChange={(e) => form.set({ active_hours: change(Number(e.target.value)) })}
    />
  );
  return (
    <ConfigForm form={form} title={t("limits.title")}>
      <Columns>
        <NumberInput form={form} name="max_emails_per_day" />
        <NumberInput form={form} name="max_pages" hint={t("hint.max_pages")} />
        {hour(t("limits.first_hour"), first, (value) => [value, last])}
        {hour(t("limits.last_hour"), last, (value) => [first, value])}
        <TextInput form={form} name="report_time" type="time" />
      </Columns>
      <Check
        label={t("field.headless")}
        checked={form.values.headless ?? false}
        onChange={(headless) => form.set({ headless })}
      />
    </ConfigForm>
  );
}
