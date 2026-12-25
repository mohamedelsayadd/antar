import type { State, Status } from "../api";
import { Problems, StatusLine } from "../StatusLine";

type Props = { state: State; status: Status | null; search: { start: () => void; running: boolean; busy: boolean } };

export function Home({ state, status, search }: Props) {
  if (!status) return null;
  return (
    <>
      <StatusLine status={status} search={search} />
      <Problems state={state} status={status} />
    </>
  );
}
