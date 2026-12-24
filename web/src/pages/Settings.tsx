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

type Props = { state: State; onState: (state: State) => void; onChange: () => void };

export function Settings({ onChange, ...props }: Props) {
  const { state } = props;
  return (
    <>
      <Applying {...props} />
      <Schedule state={state} onChange={onChange} />
      <Search {...props} />
      <Limits {...props} />
      <About {...props} />
      <Cv {...props} />
      <Details {...props} />
      <Llm state={state} onChange={onChange} />
      <Gmail {...props} />
      <LinkedIn state={state} onChange={onChange} />
    </>
  );
}
