import { useState } from "react";
import { api, type ApiError, type Found, type State } from "../api";
import { About } from "../cards/About";
import { Applying } from "../cards/Applying";
import { Cv } from "../cards/Cv";
import { Details } from "../cards/Details";
import { Gmail } from "../cards/Gmail";
import { Limits } from "../cards/Limits";
import { LinkedIn } from "../cards/LinkedIn";
import { Llm } from "../cards/Llm";
import { Schedule } from "../cards/Schedule";
import { Search } from "../cards/Search";
import { Button, Card, ErrorNote, useAction } from "../fields";
import { Check, Choice } from "../form";
import { type Key, useLanguage } from "../i18n";
import { Icon } from "../icons";
import { Layout, Steps } from "../Sidebar";
import { useTask } from "../task";

const STEPS = ["welcome", "llm", "cv", "about", "details", "search", "gmail", "linkedin", "applying", "done"] as const;
type Step = (typeof STEPS)[number];
type Mode = "quick" | "full";
type Props = { state: State; onState: (state: State) => void; onChange: () => void; onFinish: () => void; error: ApiError | null };

const TITLES: Record<Step, Key> = {
  welcome: "step.welcome",
  llm: "llm.title",
  cv: "cv.title",
  about: "about.title",
  details: "details.title",
  search: "search.title",
  gmail: "gmail.title",
  linkedin: "linkedin.title",
  applying: "applying.title",
  done: "step.done",
};

const NEEDED: Partial<Record<Step, string[]>> = {
  welcome: ["accepted_risks"],
  cv: ["cv", "years_experience"], // a setup that stopped before the details continues here, to read the CV first
  about: ["name", "email", "phone", "city", "country", "job_titles"],
  details: ["years_experience"],
  search: ["countries", "queries"],
};

function isComplete(step: Step, state: State): boolean {
  if (step === "llm") return !!state.llm && !!state.config.llm_model;
  if (step === "gmail") return state.gmail.saved;
  if (step === "linkedin") return !!state.linkedin;
  return !NEEDED[step]?.some((name) => state.missing.includes(name));
}

export const isReady = (state: State) => STEPS.every((step) => isComplete(step, state));

export function Setup({ state, onState, onChange, onFinish, error }: Props) {
  const { t } = useLanguage();
  const [number, setNumber] = useState(() => Math.max(0, STEPS.findIndex((step) => !isComplete(step, state))));
  const [mode, setMode] = useState<Mode>(() => (sessionStorage.getItem("antar_mode") as Mode) ?? "quick");
  const [showsLimits, setShowsLimits] = useState(false);
  const full = mode === "full";
  const step = STEPS[number];

  function go(to: number) {
    setShowsLimits(false);
    setNumber(to);
    window.scrollTo(0, 0);
  }
  const onDone = () => go(number + 1);
  const [isReviewed, setIsReviewed] = useState(false);
  const reading = useTask<Found>(
    "prefill",
    "/cv/prefill",
    () => {
      setIsReviewed(false);
      if (step === "cv") onDone();
    },
    true,
  );
  const found = isReviewed || !reading.result ? undefined : reading.result;
  const saving = { state, onState, onDone };

  return (
    <Layout width="small" nav={<Steps titles={STEPS.map((name) => t(TITLES[name]))} current={number} />}>
      <ErrorNote error={error} />
      <div>
        <div className="mb-4 flex flex-wrap items-baseline justify-between gap-x-4 gap-y-1">
          <h1 className="text-2xl font-semibold tracking-tight rtl:tracking-normal">{t("setup.title")}</h1>
          <p className="text-sm text-muted">{t("setup.step", { number: number + 1, count: STEPS.length })}</p>
        </div>
        <div
          role="progressbar"
          aria-label={t("setup.progress")}
          aria-valuenow={number + 1}
          aria-valuemax={STEPS.length}
          className="h-2 overflow-hidden rounded-full bg-line"
        >
          <div className="h-full rounded-full bg-primary transition-all duration-200" style={{ width: `${((number + 1) / STEPS.length) * 100}%` }} />
        </div>
      </div>
      {step === "welcome" && (
        <Welcome
          {...saving}
          mode={mode}
          onMode={(value) => {
            sessionStorage.setItem("antar_mode", value);
            setMode(value);
          }}
        />
      )}
      {step === "llm" && <Llm state={state} onChange={onChange} onDone={onDone} full={full} />}
      {step === "cv" && <Cv {...saving} reading={reading} />}
      {step === "about" && <About {...saving} found={found} />}
      {step === "details" && (
        <Details
          {...saving}
          found={found}
          full={full}
          onDone={() => {
            setIsReviewed(true); // so that a value the user deleted does not come back
            onDone();
          }}
        />
      )}
      {step === "search" && <Search {...saving} full={full} />}
      {step === "gmail" && <Gmail {...saving} />}
      {step === "linkedin" && <LinkedIn state={state} onChange={onChange} onDone={onDone} />}
      {step === "applying" &&
        (showsLimits ? (
          <Limits {...saving} />
        ) : (
          <Applying {...saving} onDone={full ? () => setShowsLimits(true) : onDone} />
        ))}
      {step === "done" && <Schedule state={state} onChange={onChange} onDone={onFinish} full={full} />}
      {number > 0 && (
        <Button look="plain" onClick={() => (showsLimits ? setShowsLimits(false) : go(number - 1))}>
          <Icon name="back" className="size-4" />
          {t("action.back")}
        </Button>
      )}
    </Layout>
  );
}

function Welcome({
  state,
  onState,
  onDone,
  mode,
  onMode,
}: Pick<Props, "state" | "onState"> & { onDone: () => void; mode: Mode; onMode: (mode: Mode) => void }) {
  const { t } = useLanguage();
  const [accepted, setAccepted] = useState(state.config.accepted_risks);
  const { busy, error, run } = useAction();
  return (
    <Card title={t("welcome.title")}>
      <p>{t("welcome.text")}</p>
      <Choice
        label={t("welcome.mode")}
        value={mode}
        onChange={onMode}
        options={[
          { value: "quick", label: t("welcome.quick"), hint: t("welcome.quick_hint") },
          { value: "full", label: t("welcome.full"), hint: t("welcome.full_hint") },
        ]}
      />
      <div className="space-y-2 rounded-lg border border-warn/25 bg-warn-bg p-4">
        <h3 className="flex items-center gap-2 font-semibold text-warn">
          <Icon name="warning" />
          {t("risk.title")}
        </h3>
        <ul className="list-disc space-y-1.5 ps-5 leading-relaxed">
          <li>{t("risk.linkedin")}</li>
          <li>{t("risk.email")}</li>
          <li>{t("risk.data")}</li>
          <li>{t("risk.cv")}</li>
        </ul>
      </div>
      <Check label={t("risk.accept")} checked={accepted} onChange={setAccepted} />
      <ErrorNote error={error} />
      <Button
        disabled={!accepted || busy}
        onClick={() =>
          run(async () => {
            onState(await api<State>("PATCH", "/config", { accepted_risks: true }));
            onDone();
          })
        }
      >
        {t("action.continue")}
      </Button>
    </Card>
  );
}
