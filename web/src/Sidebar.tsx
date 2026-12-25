import { type ReactNode, useEffect, useRef, useState } from "react";
import type { ListName } from "./api";
import { type Key, useLanguage } from "./i18n";
import { Icon, type IconName } from "./icons";
import { useTheme } from "./theme";

export type PageName = "home" | ListName | "settings";

const PAGES: { name: PageName; href: string; text: Key; icon: IconName }[] = [
  { name: "home", href: "#/", text: "nav.home", icon: "home" },
  { name: "waiting", href: "#/waiting", text: "tab.waiting", icon: "waiting" },
  { name: "applied", href: "#/applied", text: "tab.applied", icon: "applied" },
  { name: "link", href: "#/link", text: "tab.link", icon: "link" },
  { name: "settings", href: "#/settings", text: "nav.settings", icon: "settings" },
];
const WIDTHS = { small: "max-w-2xl", medium: "max-w-3xl", large: "max-w-5xl" };
const ROW = "flex w-full items-center gap-2.5 rounded-lg px-3 py-2 text-sm font-medium transition-colors";

type LayoutProps = { nav?: ReactNode; width?: keyof typeof WIDTHS; children: ReactNode };

/** The sidebar next to the page. On a phone it is a drawer behind a menu button. */
export function Layout({ nav, width = "medium", children }: LayoutProps) {
  const { t } = useLanguage();
  const [isOpen, setIsOpen] = useState(false);
  const menuButton = useRef<HTMLButtonElement>(null);
  const closeButton = useRef<HTMLButtonElement>(null);

  useEffect(() => {
    if (!isOpen) return;
    const close = () => setIsOpen(false);
    const onKey = (event: KeyboardEvent) => event.key === "Escape" && close();
    const wide = window.matchMedia("(min-width: 48rem)");
    closeButton.current?.focus();
    window.addEventListener("keydown", onKey);
    wide.addEventListener("change", close);
    return () => {
      window.removeEventListener("keydown", onKey);
      wide.removeEventListener("change", close);
      menuButton.current?.focus();
    };
  }, [isOpen]);

  return (
    <>
      <aside
        id="sidebar"
        onClick={(event) => (event.target as Element).closest("a") && setIsOpen(false)}
        className={`fixed inset-y-0 start-0 z-40 flex w-72 flex-col gap-6 overflow-y-auto border-e border-line bg-surface p-3 pt-4 md:w-66 max-md:duration-200 ${
          isOpen
            ? "max-md:shadow-float max-md:transition-transform" // visible at once, or it could not take the focus
            : "max-md:invisible max-md:-translate-x-full max-md:transition-all max-md:rtl:translate-x-full"
        }`}
      >
        <div className="flex items-center justify-between">
          <Brand />
          <button
            ref={closeButton}
            type="button"
            aria-label={t("nav.close")}
            onClick={() => setIsOpen(false)}
            className="rounded-lg p-2 text-muted hover:bg-subtle md:hidden"
          >
            <Icon name="close" />
          </button>
        </div>
        {nav}
        <Preferences />
      </aside>
      {isOpen && <div className="fixed inset-0 z-30 bg-black/40 md:hidden" onClick={() => setIsOpen(false)} />}
      <div inert={isOpen} className="min-h-dvh md:ps-66">
        <header className="sticky top-0 z-20 flex h-16 items-center justify-between border-b border-line bg-surface px-3 md:hidden">
          <Brand />
          <button
            ref={menuButton}
            type="button"
            aria-label={t("nav.open")}
            aria-expanded={isOpen}
            aria-controls="sidebar"
            onClick={() => setIsOpen(true)}
            className="rounded-lg p-2 hover:bg-subtle"
          >
            <Icon name="menu" className="size-6" />
          </button>
        </header>
        <main className={`mx-auto space-y-6 px-4 py-6 md:px-8 md:py-10 ${WIDTHS[width]}`}>{children}</main>
      </div>
    </>
  );
}

function Brand() {
  const { t } = useLanguage();
  return (
    <span className="flex items-center gap-2.5 px-2">
      <img src="/logo.png" alt="" className="size-9" />
      <span className="text-lg font-semibold">{t("app.title")}</span>
    </span>
  );
}

function Preferences() {
  const { language, setLanguage, t } = useLanguage();
  const { theme, toggle } = useTheme();
  const other = language === "ar" ? "en" : "ar";
  const look = `${ROW} text-muted hover:bg-subtle hover:text-ink`;
  return (
    <div className="mt-auto space-y-1 border-t border-line pt-4">
      <button type="button" onClick={toggle} className={look}>
        <Icon name={theme === "dark" ? "sun" : "moon"} />
        {t(theme === "dark" ? "theme.light" : "theme.dark")}
      </button>
      <button type="button" lang={other} onClick={() => setLanguage(other)} className={look}>
        <Icon name="globe" />
        {other === "en" ? "English" : "العربية"}
      </button>
    </div>
  );
}

export function Nav({ page, waiting }: { page: PageName; waiting: number }) {
  const { t } = useLanguage();
  return (
    <nav aria-label={t("nav.label")} className="space-y-1">
      {PAGES.map(({ name, href, text, icon }) => (
        <a
          key={name}
          href={href}
          aria-current={name === page ? "page" : undefined}
          className={`${ROW} ${name === page ? "bg-active text-on-active" : "text-muted hover:bg-subtle hover:text-ink"}`}
        >
          <Icon name={icon} />
          <span className="grow">{t(text)}</span>
          {name === "waiting" && waiting > 0 && (
            <span className="min-w-6 rounded-full bg-badge px-1.5 py-0.5 text-center text-xs font-semibold text-on-badge tabular-nums">
              {waiting}
            </span>
          )}
        </a>
      ))}
    </nav>
  );
}

/** The setup steps in the place of the menu. They show the way, but cannot be clicked. */
export function Steps({ titles, current }: { titles: string[]; current: number }) {
  const { t } = useLanguage();
  return (
    <ol aria-label={t("setup.progress")} className="space-y-1">
      {titles.map((title, index) => {
        const isDone = index < current;
        const isCurrent = index === current;
        const mark = isDone ? "bg-good-bg text-good" : isCurrent ? "bg-primary text-on-primary" : "bg-subtle text-muted";
        return (
          <li
            key={title}
            aria-current={isCurrent ? "step" : undefined}
            className={`${ROW} ${isCurrent ? "bg-active text-on-active" : "text-muted"}`}
          >
            <span className={`grid size-6 shrink-0 place-items-center rounded-full text-xs tabular-nums ${mark}`}>
              {isDone ? <Icon name="check" className="size-3.5" /> : index + 1}
            </span>
            {title}
          </li>
        );
      })}
    </ol>
  );
}
