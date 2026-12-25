import { type ReactNode, useEffect } from "react";
import type { State } from "../api";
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
import { Uninstall } from "../cards/Uninstall";
import { type Key, useLanguage } from "../i18n";
import { PageHeader } from "../ui";

const ANCHOR = "scroll-mt-20 md:scroll-mt-10"; // below the bar of a phone

type Props = { card: string; state: State; onState: (state: State) => void; onChange: () => void };

export function Settings({ card, onChange, ...props }: Props) {
  const { t } = useLanguage();
  const { state } = props;
  useEffect(() => document.getElementById(card)?.scrollIntoView?.(), [card]);
  return (
    <>
      <PageHeader title={t("nav.settings")} />
      <Group title="settings.job" text="settings.job_text">
        <Applying {...props} />
        <div id="schedule" className={ANCHOR}>
          <Schedule state={state} onChange={onChange} />
        </div>
        <Search {...props} />
        <Limits {...props} />
      </Group>
      <Group title="settings.profile" text="settings.profile_text">
        <About {...props} />
        <Cv {...props} />
        <Details {...props} />
      </Group>
      <Group title="settings.accounts" text="settings.accounts_text">
        <div id="llm" className={ANCHOR}>
          <Llm state={state} onChange={onChange} />
        </div>
        <Gmail {...props} />
        <div id="linkedin" className={ANCHOR}>
          <LinkedIn state={state} onChange={onChange} />
        </div>
      </Group>
      <Group title="settings.app" text="settings.app_text">
        <Uninstall />
      </Group>
    </>
  );
}

/** Cards that belong together, next to what they are about. */
function Group({ title, text, children }: { title: Key; text: Key; children: ReactNode }) {
  const { t } = useLanguage();
  return (
    <div className="grid gap-4 border-t border-line pt-8 lg:grid-cols-[13rem_minmax(0,1fr)] lg:gap-10">
      <div className="self-start lg:sticky lg:top-10">
        <h2 className="font-semibold">{t(title)}</h2>
        <p className="mt-1 text-sm text-muted">{t(text)}</p>
      </div>
      <div className="space-y-6">{children}</div>
    </div>
  );
}
