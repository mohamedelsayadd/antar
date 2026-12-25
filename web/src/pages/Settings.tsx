import { useEffect } from "react";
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
import { useLanguage } from "../i18n";
import { PageHeader } from "../ui";

type Props = { card: string; state: State; onState: (state: State) => void; onChange: () => void };

export function Settings({ card, onChange, ...props }: Props) {
  const { t } = useLanguage();
  const { state } = props;
  useEffect(() => document.getElementById(card)?.scrollIntoView?.(), [card]);
  return (
    <>
      <PageHeader title={t("nav.settings")} />
      <Applying {...props} />
      <div id="schedule">
        <Schedule state={state} onChange={onChange} />
      </div>
      <Search {...props} />
      <Limits {...props} />
      <About {...props} />
      <Cv {...props} />
      <Details {...props} />
      <div id="llm">
        <Llm state={state} onChange={onChange} />
      </div>
      <Gmail {...props} />
      <div id="linkedin">
        <LinkedIn state={state} onChange={onChange} />
      </div>
      <Uninstall />
    </>
  );
}
