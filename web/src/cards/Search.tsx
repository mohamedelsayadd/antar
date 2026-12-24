import { Button } from "../fields";
import { type CardProps, Check, Columns, ConfigForm, ListInput, TextInput, useConfigForm } from "../form";
import { useLanguage } from "../i18n";

export function Search({ full = true, ...props }: CardProps & { full?: boolean }) {
  const { t } = useLanguage();
  const names = ["countries", "remote", "excluded_countries", "current_salary", "expected_salary", "queries"] as const;
  const form = useConfigForm(full ? names : ["queries"], props);
  const { queries, max_queries } = props.state.config;
  return (
    <ConfigForm form={form} title={t("search.title")}>
      <p>{t("search.text")}</p>
      {full ? (
        <>
          <Columns>
            <ListInput form={form} name="countries" hint={t("hint.list")} />
            <ListInput form={form} name="excluded_countries" hint={t("hint.list")} />
            <TextInput form={form} name="current_salary" hint={t("hint.current_salary")} />
            <TextInput form={form} name="expected_salary" hint={t("hint.expected_salary")} />
          </Columns>
          <Check
            label={t("field.remote")}
            checked={form.values.remote ?? false}
            onChange={(remote) => form.set({ remote })}
          />
          <ListInput lines form={form} name="queries" hint={t("hint.queries", { max: max_queries })} />
          <Button look="plain" onClick={() => form.set({ queries: [] })}>
            {t("search.reset")}
          </Button>
          {form.values.queries?.length === 0 && <p>{t("search.reset_note")}</p>}
        </>
      ) : (
        <ul className="space-y-2">
          {queries.map((query) => (
            <li key={query} className="rounded-lg bg-slate-50 px-3 py-2">
              <bdi>{query}</bdi>
            </li>
          ))}
        </ul>
      )}
    </ConfigForm>
  );
}
