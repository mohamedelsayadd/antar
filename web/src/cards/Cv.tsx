import { useState } from "react";
import { api, ApiError, type State } from "../api";
import { Card, ErrorNote, Notice, useAction } from "../fields";
import type { CardProps } from "../form";
import { useLanguage } from "../i18n";

const MAX_BYTES = 10_000_000;

export function Cv({ state, onState }: CardProps) {
  const { t } = useLanguage();
  const [isOver, setIsOver] = useState(false);
  const { busy, error, run } = useAction();

  function upload(file: File | undefined) {
    if (!file) return;
    run(async () => {
      if (file.size > MAX_BYTES) throw new ApiError("cv_too_large");
      onState(await api<State>("PUT", "/cv", file));
    });
  }

  return (
    <Card title={t("cv.title")}>
      <label
        className={`block cursor-pointer rounded-lg border-2 border-dashed p-6 text-center focus-within:border-brand ${
          isOver ? "border-brand bg-brand/5" : "border-slate-300"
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
          disabled={busy}
          onChange={(e) => {
            upload(e.target.files?.[0]);
            e.target.value = "";
          }}
        />
        {t(busy ? "action.working" : "cv.drop")}
      </label>
      {!state.missing.includes("cv") && !error && <Notice look="good">{t("cv.saved")}</Notice>}
      <ErrorNote error={error} />
      <p className="text-sm text-slate-600">{t(state.config.tailor_cv ? "cv.tailored" : "cv.attached")}</p>
    </Card>
  );
}
