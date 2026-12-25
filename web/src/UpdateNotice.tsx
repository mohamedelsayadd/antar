import { useEffect, useState } from "react";
import { api, ApiError, page, type Update } from "./api";
import { Button, ErrorNote, Notice, useAction } from "./fields";
import { useLanguage } from "./i18n";

const SCRIPT = "https://raw.githubusercontent.com/mohamedelsayadd/antar/main/install";
const INSTALL = navigator.userAgent.includes("Windows")
  ? `powershell -ExecutionPolicy ByPass -c "(iwr -useb ${SCRIPT}.ps1).Content | iex"`
  : `curl -LsSf ${SCRIPT}.sh | sh`;
const TRIES = 90; // every 2 seconds: 3 minutes

const pause = () => new Promise((resolve) => setTimeout(resolve, 2000));

/** True once the new server answers. The old one may still do so for a moment. */
async function isBack(version: string): Promise<boolean> {
  let wasGone = false;
  for (let tries = 0; tries < TRIES; tries++) {
    await pause();
    try {
      const { current } = await api<Update>("GET", "/update");
      if (wasGone || current !== version) return true;
    } catch (e) {
      if (!(e instanceof ApiError && e.code === "offline")) return false;
      wasGone = true;
    }
  }
  return false;
}

export function UpdateNotice({ onUpdating }: { onUpdating: (isUpdating: boolean) => void }) {
  const { t } = useLanguage();
  const [update, setUpdate] = useState<Update | null>(null);
  const [isUpdating, setIsUpdating] = useState(false);
  const { error, busy, run } = useAction();

  useEffect(() => {
    api<Update>("GET", "/update").then(setUpdate, () => {}); // not worth an error on the page
  }, []);
  if (!update?.available) return null;

  function show(value: boolean) {
    setIsUpdating(value);
    onUpdating(value);
  }
  const start = () =>
    run(async () => {
      await api("POST", "/update");
      show(true);
      if (await isBack(update.current)) return page.reload();
      setUpdate({ ...update, failed: true });
      show(false);
    });

  if (isUpdating) return <Notice>{t("update.running")}</Notice>;
  const needsHelp = update.failed || error?.code === "update_not_possible";
  return (
    <Notice look={update.failed ? "bad" : "info"}>
      <div className="space-y-3">
        <p>{update.failed ? t("update.failed") : t("update.available", { version: update.latest })}</p>
        <ErrorNote error={error} />
        {needsHelp && (
          <>
            <p>{t("update.manual")}</p>
            <bdi dir="ltr" className="block overflow-x-auto rounded bg-surface p-2 font-mono text-sm">
              {INSTALL}
            </bdi>
          </>
        )}
        <Button look="plain" onClick={start} disabled={busy}>
          {t(update.failed ? "update.again" : "update.start")}
        </Button>
      </div>
    </Notice>
  );
}
