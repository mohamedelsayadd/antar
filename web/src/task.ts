import { useEffect, useRef, useState } from "react";
import { api } from "./api";
import { useAction } from "./fields";

export type Task<T> = {
  name: string;
  state: "running" | "done" | "failed";
  link: string;
  result: T;
  error: { code: string; value: string } | null;
};

/** Starts a step that takes minutes and follows it, also after a reload of the page. With `keep`, a reload also brings back how it ended. */
export function useTask<T>(name: string, path: string, onDone: (result: T) => void, keep = false) {
  const [task, setTask] = useState<Task<T> | null>(null);
  const { error, busy, run } = useAction();
  const done = useRef(onDone);
  done.current = onDone;
  const state = task?.state;

  useEffect(() => {
    run(async () => {
      const current = await api<Task<T> | null>("GET", "/task");
      if (current?.name === name && (keep || current.state === "running")) setTask(current);
    });
  }, []);

  useEffect(() => {
    if (state === "done") done.current(task!.result);
    if (state !== "running") return;
    const timer = setInterval(() => run(async () => setTask(await api<Task<T>>("GET", "/task"))), 1000);
    return () => clearInterval(timer);
  }, [state]);

  return {
    start: () => run(async () => setTask(await api<Task<T>>("POST", path))),
    running: state === "running",
    link: task?.link ?? "",
    result: state === "done" ? task!.result : null,
    error: error ?? task?.error ?? null,
    busy: busy || state === "running",
  };
}
