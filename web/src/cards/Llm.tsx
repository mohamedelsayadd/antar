import { useState } from "react";
import { api, type State } from "../api";
import { Button, Card, ErrorNote, Field, Notice, useAction } from "../fields";
import { Check, Choice, Continue } from "../form";
import { useLanguage } from "../i18n";
import { useTask } from "../task";

type Props = { state: State; onChange: () => void; onDone?: () => void; full?: boolean };
type Way = "chatgpt" | "claude" | "key";

export function Llm({ state, onChange, onDone, full = true }: Props) {
  const { t } = useLanguage();
  const { llm_provider, llm_model } = state.config;
  const [way, setWay] = useState<Way>(llm_provider);
  const connected = state.llm === "ok" && !!llm_model;
  return (
    <Card title={t("llm.title")}>
      {connected && (
        <Notice look="good">
          {t("llm.connected")} <bdi>{`${llm_provider === "claude" ? "Claude" : "ChatGPT"} · ${llm_model}`}</bdi>
        </Notice>
      )}
      {state.llm === "expired" && <Notice look="warning">{t("error.login_expired")}</Notice>}
      {connected && full && <Model model={llm_model} onChange={onChange} />}
      <Choice<Way>
        label={t(connected ? "llm.change" : "llm.choose")}
        value={way}
        onChange={setWay}
        options={[
          { value: "chatgpt", label: t("llm.chatgpt"), hint: t("llm.chatgpt_hint") },
          { value: "claude", label: t("llm.claude"), hint: t("llm.claude_hint") },
          { value: "key", label: t("llm.key"), hint: t("llm.key_hint") },
        ]}
      />
      {way === "chatgpt" && <ChatGpt onChange={onChange} />}
      {way === "claude" && <Claude onChange={onChange} />}
      {way === "key" && <ApiKey onChange={onChange} />}
      <Continue onDone={onDone} disabled={!connected} />
    </Card>
  );
}

function ChatGpt({ onChange }: { onChange: () => void }) {
  const { t } = useLanguage();
  const login = useTask("chatgpt", "/llm/chatgpt", onChange);
  return (
    <>
      <Button look="plain" onClick={login.start} disabled={login.busy}>
        {t("llm.chatgpt_button")}
      </Button>
      {login.running && <Waiting link={login.link} />}
      <ErrorNote error={login.error} />
    </>
  );
}

function Waiting({ link }: { link: string }) {
  const { t } = useLanguage();
  return (
    <Notice>
      {t("llm.waiting")}{" "}
      {link && (
        <a href={link} target="_blank" rel="noopener noreferrer" className="font-medium text-brand underline">
          {t("llm.open")}
        </a>
      )}
    </Notice>
  );
}

function Claude({ onChange }: { onChange: () => void }) {
  const { t } = useLanguage();
  const [accepted, setAccepted] = useState(false);
  const [url, setUrl] = useState("");
  const [code, setCode] = useState("");
  const { busy, error, run } = useAction();
  return (
    <>
      <Notice look="warning">{t("llm.claude_warning")}</Notice>
      <Check label={t("llm.claude_accept")} checked={accepted} onChange={setAccepted} />
      <Button
        look="plain"
        disabled={!accepted || busy}
        onClick={() =>
          run(async () => setUrl((await api<{ url: string }>("POST", "/llm/claude", { accept_risk: true })).url))
        }
      >
        {t("llm.claude_button")}
      </Button>
      {url && (
        <>
          <Waiting link={url} />
          <Field label={t("llm.code")} hint={t("llm.code_hint")} value={code} onChange={(e) => setCode(e.target.value)} />
          <Button
            disabled={!code.trim() || busy}
            onClick={() =>
              run(async () => {
                await api("POST", "/llm/claude/code", { code });
                setUrl("");
                setCode("");
                onChange();
              })
            }
          >
            {t(busy ? "action.working" : "action.connect")}
          </Button>
        </>
      )}
      <ErrorNote error={error} />
    </>
  );
}

function ApiKey({ onChange }: { onChange: () => void }) {
  const { t } = useLanguage();
  const [key, setKey] = useState("");
  const { busy, error, run } = useAction();
  return (
    <>
      <Field
        type="password"
        autoComplete="off"
        label={t("llm.key")}
        value={key}
        onChange={(e) => setKey(e.target.value)}
      />
      <a
        href="https://platform.claude.com/settings/keys"
        target="_blank"
        rel="noopener noreferrer"
        className="block font-medium text-brand underline"
      >
        {t("llm.key_link")}
      </a>
      <Button
        look="plain"
        disabled={!key.trim() || busy}
        onClick={() =>
          run(async () => {
            await api("POST", "/llm/claude/key", { key });
            setKey("");
            onChange();
          })
        }
      >
        {t(busy ? "action.working" : "action.connect")}
      </Button>
      <ErrorNote error={error} />
    </>
  );
}

function Model({ model, onChange }: { model: string; onChange: () => void }) {
  const { t } = useLanguage();
  const [models, setModels] = useState<string[] | null>(null);
  const { busy, error, run } = useAction();
  return (
    <div className="space-y-2">
      {models ? (
        <label className="block text-sm font-medium">
          {t("llm.model")}
          <select
            dir="ltr"
            className="mt-1 block w-full rounded-lg border border-slate-300 bg-white px-3 py-2"
            value={model}
            disabled={busy}
            onChange={(e) =>
              run(async () => {
                await api("PUT", "/llm/model", { model: e.target.value });
                onChange();
              })
            }
          >
            {[...new Set([model, ...models])].map((name) => (
              <option key={name}>{name}</option>
            ))}
          </select>
        </label>
      ) : (
        <Button
          look="plain"
          disabled={busy}
          onClick={() => run(async () => setModels((await api<{ models: string[] }>("GET", "/llm/models")).models))}
        >
          {t("llm.model_button")}
        </Button>
      )}
      <ErrorNote error={error} />
    </div>
  );
}
