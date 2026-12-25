import { useState } from "react";
import { api, type State } from "../api";
import { Button, Card, ErrorNote, Field, Notice, useAction } from "../fields";
import { type CardProps, Continue } from "../form";
import { type Key, useLanguage } from "../i18n";

const LINK = "https://myaccount.google.com/apppasswords";
/** To show a screenshot under a step, import it and set `image`. */
const GUIDE: { text: Key; image?: string }[] = [
  { text: "gmail.step1" },
  { text: "gmail.step2" },
  { text: "gmail.step3" },
  { text: "gmail.step4" },
];

export function Gmail({ state, onState, onDone }: CardProps) {
  const { t } = useLanguage();
  const [address, setAddress] = useState(state.gmail.address || state.config.email);
  const [password, setPassword] = useState("");
  const [sentTo, setSentTo] = useState("");
  const { busy, error, run } = useAction();

  const save = () =>
    run(async () => {
      setSentTo("");
      onState(await api<State>("PUT", "/gmail", { address, password }));
      setPassword("");
    });
  const test = () =>
    run(async () => {
      setSentTo("");
      setSentTo((await api<{ to: string }>("POST", "/gmail/test")).to);
    });

  return (
    <Card title={t("gmail.title")}>
      <p>{t("gmail.text")}</p>
      <ol className="list-decimal space-y-2 ps-6">
        {GUIDE.map(({ text, image }) => (
          <li key={text}>
            {t(text)}
            {image && <img src={image} alt="" className="mt-2 rounded-lg border border-slate-300" />}
          </li>
        ))}
      </ol>
      <a href={LINK} target="_blank" rel="noopener noreferrer" className="block font-medium text-brand underline">
        {t("gmail.link")}
      </a>
      <Notice>{t("gmail.two_step")}</Notice>
      <Field
        type="email"
        label={t("gmail.address")}
        error={error?.fields.includes("address") ? t("invalid.email") : undefined}
        value={address}
        onChange={(e) => setAddress(e.target.value)}
      />
      <Field
        type="password"
        autoComplete="off"
        label={t("gmail.password")}
        hint={state.gmail.saved ? t("gmail.password_saved") : undefined}
        value={password}
        onChange={(e) => setPassword(e.target.value)}
      />
      {state.gmail.saved && !error && (
        <Notice look="good">
          {t("gmail.connected")} <bdi>{state.gmail.address}</bdi>
        </Notice>
      )}
      {sentTo && (
        <Notice look="good">
          {t("gmail.sent")} <bdi>{sentTo}</bdi>
        </Notice>
      )}
      <ErrorNote error={error} />
      <div className="flex flex-wrap gap-3">
        <Button look={state.gmail.saved ? "plain" : "primary"} onClick={save} disabled={busy || !password.trim()}>
          {t(busy ? "action.working" : "action.connect")}
        </Button>
        <Button look="plain" onClick={test} disabled={busy || !state.gmail.saved}>
          {t("gmail.test")}
        </Button>
      </div>
      <Continue onDone={onDone} disabled={!state.gmail.saved} />
    </Card>
  );
}
