import { useState } from "react";
import { api, type State } from "../api";
import { Button, Card, ErrorNote, Field, INPUT, Notice, useAction } from "../fields";
import { Check, Choice, Continue } from "../form";
import { useLanguage } from "../i18n";
import { useTask } from "../task";

type Props = { state: State; onChange: () => void; onDone?: () => void; full?: boolean };
type Way = "chatgpt" | "openai_key" | "claude" | "claude_key";

const KEYS = {
  openai_key: { provider: "chatgpt", link: "https://platform.openai.com/api-keys" },
  claude_key: { provider: "claude", link: "https://platform.claude.com/settings/keys" },
} as const;

export function Llm({ state, onChange, onDone, full = true }: Props) {
  const { t } = useLanguage();
  const { llm_provider, llm_model } = state.config;
  const [way, setWay] = useState<Way>(
    state.llm_key ? (llm_provider === "claude" ? "claude_key" : "openai_key") : llm_provider,
  );
  const connected = state.llm === "ok" && !!llm_model;
  return (
    <Card title={t("llm.title")}>
      {connected && (
        <Notice look="good">
          {t("llm.connected")} <bdi>{`${llm_provider === "claude" ? "Claude" : state.llm_key ? "OpenAI" : "ChatGPT"} · ${llm_model}`}</bdi>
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
          { value: "openai_key", label: t("llm.openai_key"), hint: t("llm.openai_key_hint") },
          { value: "claude", label: t("llm.claude"), hint: t("llm.claude_hint") },
          { value: "claude_key", label: t("llm.claude_key"), hint: t("llm.claude_key_hint") },
        ]}
      />
      {way === "chatgpt" && <ChatGpt onChange={onChange} />}
      {way === "claude" && <Claude onChange={onChange} />}
      {(way === "openai_key" || way === "claude_key") && <ApiKey key={way} way={way} onChange={onChange} />}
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
        <a href={link} target="_blank" rel="noopener noreferrer" className="font-medium text-link underline">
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

function ApiKey({ way, onChange }: { way: keyof typeof KEYS; onChange: () => void }) {
  const { t } = useLanguage();
  const { provider, link } = KEYS[way];
  const [key, setKey] = useState("");
  const { busy, error, run } = useAction();
  return (
    <>
      <Field
        type="password"
        autoComplete="off"
        label={t(`llm.${way}`)}
        value={key}
        onChange={(e) => setKey(e.target.value)}
      />
      <a
        href={link}
        target="_blank"
        rel="noopener noreferrer"
        className="block font-medium text-link underline"
      >
        {t(`llm.${way}_link`)}
      </a>
      <Button
        look="plain"
        disabled={!key.trim() || busy}
        onClick={() =>
          run(async () => {
            await api("POST", `/llm/${provider}/key`, { key });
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
            className={`${INPUT} border-control/60`}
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
