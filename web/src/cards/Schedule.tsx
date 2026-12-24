import { api, type State } from "../api";
import { Button, Card, ErrorNote, Notice, useAction } from "../fields";
import { useLanguage } from "../i18n";

/** With onDone it is the last setup step. */
export function Schedule({
  state,
  onChange,
  onDone,
  full = true,
}: {
  state: State;
  onChange: () => void;
  onDone?: () => void;
  full?: boolean;
}) {
  const { t } = useLanguage();
  const { busy, error, run } = useAction();
  const turn = (on: boolean) =>
    run(async () => {
      await api("PUT", "/schedule", { on });
      onChange();
      onDone?.();
    });
  if (onDone) {
    return (
      <Card title={t("done.title")}>
        <p>{t("schedule.text")}</p>
        <p>{t(state.config.ask_before_applying ? "done.ask" : "done.auto")}</p>
        <ErrorNote error={error} />
        <div className="flex flex-wrap gap-3">
          <Button onClick={() => turn(true)} disabled={busy}>
            {t(busy ? "action.working" : "done.start")}
          </Button>
          {(full || error) && (
            <Button look="plain" onClick={onDone} disabled={busy}>
              {t("done.later")}
            </Button>
          )}
        </div>
      </Card>
    );
  }
  return (
    <Card title={t("schedule.title")}>
      <p>{t("schedule.text")}</p>
      <Notice look={state.schedule ? "good" : "warning"}>{t(state.schedule ? "schedule.on" : "schedule.off")}</Notice>
      <ErrorNote error={error} />
      <Button look="plain" onClick={() => turn(!state.schedule)} disabled={busy}>
        {t(busy ? "action.working" : state.schedule ? "schedule.turn_off" : "schedule.turn_on")}
      </Button>
    </Card>
  );
}
