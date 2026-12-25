import { createContext, type ReactNode, useCallback, useContext, useEffect, useRef, useState } from "react";
import { useLanguage } from "./i18n";
import { Icon } from "./icons";

const SECONDS = 5;

type Look = "good" | "bad";
type Item = { id: number; text: string; look: Look };

const Context = createContext<(text: string, look?: Look) => void>(() => {});

/** Shows a short message that needs no answer. Problems stay until the user closes them. */
export const useToast = () => useContext(Context);

export function ToastProvider({ children }: { children: ReactNode }) {
  const [items, setItems] = useState<Item[]>([]);
  const lastId = useRef(0);
  const show = useCallback((text: string, look: Look = "good") => {
    const item = { id: ++lastId.current, text, look };
    setItems((old) => [...old.filter((other) => other.text !== text), item]);
  }, []);
  const close = useCallback((id: number) => setItems((old) => old.filter((item) => item.id !== id)), []);
  return (
    <Context value={show}>
      {children}
      <div
        aria-live="polite"
        className="pointer-events-none fixed inset-x-4 bottom-4 z-50 flex flex-col items-end gap-3 sm:start-auto sm:w-96"
      >
        {items.map((item) => (
          <Toast key={item.id} {...item} onClose={close} />
        ))}
      </div>
    </Context>
  );
}

function Toast({ id, text, look, onClose }: Item & { onClose: (id: number) => void }) {
  const { t } = useLanguage();
  const [isHeld, setIsHeld] = useState(false);
  const isBad = look === "bad";
  useEffect(() => {
    if (isBad || isHeld) return;
    const timer = setTimeout(() => onClose(id), SECONDS * 1000);
    return () => clearTimeout(timer);
  }, [isHeld]);
  const hold = () => setIsHeld(true);
  const release = () => setIsHeld(false);
  return (
    <div
      role={isBad ? "alert" : undefined}
      onMouseEnter={hold}
      onMouseLeave={release}
      onFocus={hold}
      onBlur={release}
      className="pointer-events-auto flex w-full items-start gap-3 rounded-xl border border-line bg-surface p-4 text-sm shadow-float transition duration-200 starting:translate-y-2 starting:opacity-0"
    >
      <Icon name={isBad ? "warning" : "check"} className={`size-5 ${isBad ? "text-bad" : "text-good"}`} />
      <p className="grow font-medium">{text}</p>
      <button
        type="button"
        aria-label={t("action.close")}
        onClick={() => onClose(id)}
        className="-m-1 rounded-md p-1 text-muted hover:bg-subtle hover:text-ink"
      >
        <Icon name="close" className="size-4" />
      </button>
    </div>
  );
}
