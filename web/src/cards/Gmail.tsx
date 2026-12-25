import { useState } from "react";
import { api, type State } from "../api";
import { Button, ButtonLink, Card, ErrorNote, Field, Notice, useAction } from "../fields";
import { type CardProps, Continue } from "../form";
import { type Key, useLanguage } from "../i18n";

/** To show a screenshot in a step, import it and set `image`. */
const GUIDE: { title: Key; text: Key; link: Key; href: string; image?: string }[] = [
  {
    title: "gmail.step1",
    text: "gmail.step1_text",
    link: "gmail.step1_link",
    href: "https://myaccount.google.com/signinoptions/twosv",
  },
  {
    title: "gmail.step2",
    text: "gmail.step2_text",
    link: "gmail.step2_link",
    href: "https://myaccount.google.com/apppasswords",
  },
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
      <ol className="space-y-6">
        {GUIDE.map(({ title, text, link, href, image }, index) => (
          <li key={title} className="flex gap-4">
            <span className="grid size-7 shrink-0 place-items-center rounded-full bg-active text-xs font-semibold text-on-active">
              {index + 1}
            </span>
            <div className="space-y-2">
              <h3 className="font-semibold">{t(title)}</h3>
              <p className="text-muted">{t(text)}</p>
              {image && <img src={image} alt="" className="rounded-lg border border-line" />}
              <ButtonLink look="plain" href={href}>
                {t(link)}
              </ButtonLink>
            </div>
          </li>
        ))}
      </ol>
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
