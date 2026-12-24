import type { State } from "../api";
import { Button, Card, ErrorNote, Notice } from "../fields";
import { Continue } from "../form";
import { useLanguage } from "../i18n";
import { useTask } from "../task";

type Props = { state: State; onChange: () => void; onDone?: () => void };

export function LinkedIn({ state, onChange, onDone }: Props) {
  const { t, date } = useLanguage();
  const login = useTask<{ search: "ok" | "warning" | "skipped" }>("linkedin", "/linkedin", onChange);
  const connected = state.linkedin === "ok";
  const isPaused = !!state.cooldown_until && new Date(state.cooldown_until) > new Date();
  return (
    <Card title={t("linkedin.title")}>
      <p>{t("linkedin.text")}</p>
      {state.linkedin === "expired" && !login.running && <Notice look="warning">{t("linkedin.expired")}</Notice>}
      {isPaused && <Notice look="warning">{t("linkedin.paused", { date: date(state.cooldown_until) })}</Notice>}
      {connected && !login.busy && !login.error && <Notice look="good">{t("linkedin.connected")}</Notice>}
      {login.result?.search === "warning" && <Notice look="warning">{t("linkedin.language")}</Notice>}
      {login.running && <Notice>{t("linkedin.waiting")}</Notice>}
      <ErrorNote error={login.error} />
      <Button look={connected ? "plain" : "primary"} onClick={login.start} disabled={login.busy}>
        {t(connected ? "linkedin.again" : "linkedin.connect")}
      </Button>
      <Continue onDone={onDone} disabled={!connected || login.running} />
    </Card>
  );
}
