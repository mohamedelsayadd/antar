import { useState } from "react";
import { api, ApiError, type State } from "../api";
import { Button, Card, ErrorNote, Notice, useAction } from "../fields";
import { type CardProps, Continue } from "../form";
import { useLanguage } from "../i18n";
import { Icon } from "../icons";
import type { useTask } from "../task";
import { useToast } from "../toast";

const MAX_BYTES = 10_000_000;

/** With `reading`, which only setup gives, a new CV is read at once to fill the profile. */
type Props = CardProps & { reading?: ReturnType<typeof useTask> };

export function Cv({ state, onState, onDone, reading }: Props) {
  const { t } = useLanguage();
  const [isOver, setIsOver] = useState(false);
  const toast = useToast();
  const { busy, error, run } = useAction();
  const [triedAgain, setTriedAgain] = useState(false);
  const isMissing = state.missing.includes("cv");
  // From a setup that stopped before the details, so nobody reviewed them yet.
  const isUnread = !!reading && !reading.result && state.missing.includes("years_experience");

  function upload(file: File | undefined) {
    if (!file || busy || reading?.busy) return;
    run(async () => {
      if (file.size > MAX_BYTES) throw new ApiError("cv_too_large");
      onState(await api<State>("PUT", "/cv", file));
      if (!reading) return toast(t("action.saved"));
      setTriedAgain(false);
      reading.start();
    });
  }

  return (
    <Card title={t("cv.title")}>
      <label
        className={`block cursor-pointer rounded-lg border-2 border-dashed p-8 text-center font-medium transition-colors focus-within:border-focus hover:border-control ${
          isOver ? "border-primary bg-active" : "border-line"
        }`}
        onDragOver={(e) => {
          e.preventDefault();
          setIsOver(true);
        }}
        onDragLeave={() => setIsOver(false)}
        onDrop={(e) => {
          e.preventDefault();
          setIsOver(false);
          upload(e.dataTransfer.files[0]);
        }}
      >
        <input
          type="file"
          accept="application/pdf,.pdf"
          className="sr-only"
          disabled={busy || reading?.busy}
          onChange={(e) => {
            upload(e.target.files?.[0]);
            e.target.value = "";
          }}
        />
        <Icon name="upload" className="mx-auto mb-3 size-6 text-muted" />
        {t(busy ? "action.working" : "cv.drop")}
      </label>
      {!isMissing && !error && !reading?.running && <Notice look="good">{t("cv.saved")}</Notice>}
      <ErrorNote error={error} />
      {reading?.running && <Notice>{t("cv.reading")}</Notice>}
      <ErrorNote error={reading?.error ?? null} />
      <p className="text-sm text-muted">{t(state.config.tailor_cv ? "cv.tailored" : "cv.attached")}</p>
      {reading?.error ? (
        <div className="flex flex-wrap gap-3">
          {!triedAgain && (
            <Button
              disabled={reading.busy}
              onClick={() => {
                setTriedAgain(true);
                reading.start();
              }}
            >
              {t("update.again")}
            </Button>
          )}
          <Button look="plain" disabled={reading.busy || isMissing} onClick={onDone}>
            {t("cv.myself")}
          </Button>
        </div>
      ) : (
        <Continue onDone={isUnread ? reading.start : onDone} disabled={isMissing || busy || !!reading?.busy} />
      )}
    </Card>
  );
}
