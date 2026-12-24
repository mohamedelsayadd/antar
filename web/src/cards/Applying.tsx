import { useState } from "react";
import { Field, Notice } from "../fields";
import { type CardProps, Check, Choice, ConfigForm, useConfigForm } from "../form";
import { useLanguage } from "../i18n";

const MAX_NOTES = 2000;

export function Applying(props: CardProps) {
  const { t } = useLanguage();
  const form = useConfigForm(["ask_before_applying", "notes"], props);
  const [confirmed, setConfirmed] = useState(false);
  const isNewlyAutomatic = !form.values.ask_before_applying && props.state.config.ask_before_applying;
  return (
    <ConfigForm form={form} title={t("applying.title")} disabled={isNewlyAutomatic && !confirmed}>
      <Choice
        label={t("applying.mode")}
        value={form.values.ask_before_applying ? "ask" : "auto"}
        onChange={(mode) => {
          setConfirmed(false);
          form.set({ ask_before_applying: mode === "ask" });
        }}
        options={[
          { value: "ask", label: t("applying.ask"), hint: t("applying.ask_hint") },
          { value: "auto", label: t("applying.auto"), hint: t("applying.auto_hint") },
        ]}
      />
      {isNewlyAutomatic && (
        <Notice look="warning">
          <p className="mb-2">{t("applying.auto_warning")}</p>
          <Check label={t("applying.auto_confirm")} checked={confirmed} onChange={setConfirmed} />
        </Notice>
      )}
      <Field
        multiline
        maxLength={MAX_NOTES}
        label={t("field.notes")}
        hint={t("hint.notes")}
        value={form.values.notes ?? ""}
        onChange={(e) => form.set({ notes: e.target.value })}
      />
    </ConfigForm>
  );
}
