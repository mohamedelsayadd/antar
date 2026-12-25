import type { ReactNode } from "react";
import { useLanguage } from "./i18n";
import { Icon, type IconName } from "./icons";

export function PageHeader({ title, text }: { title: string; text?: string }) {
  return (
    <header>
      <h1 className="text-2xl font-semibold tracking-tight rtl:tracking-normal">{title}</h1>
      {text && <p className="mt-1 text-muted">{text}</p>}
    </header>
  );
}

const BADGES = { neutral: "bg-subtle text-muted", good: "bg-good-bg text-good", warning: "bg-warn-bg text-warn" };

export function Badge({ look = "neutral", icon, children }: { look?: keyof typeof BADGES; icon?: IconName; children: ReactNode }) {
  return (
    <span className={`inline-flex items-center gap-1.5 rounded-full px-2.5 py-1 text-xs font-medium ${BADGES[look]}`}>
      {icon && <Icon name={icon} className="size-3.5" />}
      {children}
    </span>
  );
}

/** One number that leads to its list. */
export function Stat({ icon, href, label, note, value }: { icon: IconName; href: string; label: string; note: string; value?: number | string }) {
  return (
    <a
      href={href}
      className="group flex items-center gap-4 rounded-xl border border-line bg-surface p-5 shadow-card transition-colors hover:border-control sm:flex-col sm:items-stretch md:p-6"
    >
      <span className="flex items-center gap-2 text-sm font-medium text-muted max-sm:order-2 max-sm:grow">
        <span className="grid size-8 place-items-center rounded-lg bg-active text-on-active">
          <Icon name={icon} className="size-4" />
        </span>
        <span className="grow">{label}</span>
        <Icon name="forward" className="size-4 max-sm:hidden" />
      </span>
      <span className="max-sm:order-3">
        {value === undefined ? (
          <Bone className="h-10 w-12" />
        ) : (
          <span className="block text-[2rem]/10 font-semibold tabular-nums">{value}</span>
        )}
        <span className="mt-1 block text-sm text-muted max-sm:hidden">{note}</span>
      </span>
    </a>
  );
}

export function EmptyState({ icon, image, title, text }: { icon?: IconName; image?: string; title?: string; text: string }) {
  return (
    <div className="flex flex-col items-center gap-4 rounded-xl border border-dashed border-line bg-surface px-6 py-12 text-center">
      {icon && (
        <span className="grid size-12 place-items-center rounded-full bg-active text-on-active">
          <Icon name={icon} className="size-6" />
        </span>
      )}
      {image && <img src={image} alt="" className="size-24 rounded-full object-cover object-top" />}
      <div className="max-w-sm space-y-1">
        {title && <p className="font-semibold">{title}</p>}
        <p className="text-muted">{text}</p>
      </div>
    </div>
  );
}

export const Bone = ({ className }: { className: string }) => (
  <span className={`block animate-pulse rounded-md bg-subtle ${className}`} />
);

/** Grey shapes in the place of cards that are loading. */
export function Skeleton({ cards = 2 }: { cards?: number }) {
  const { t } = useLanguage();
  return (
    <div role="status" className="space-y-6">
      <span className="sr-only">{t("page.loading")}</span>
      {Array.from({ length: cards }, (_, index) => (
        <div key={index} className="space-y-4 rounded-xl border border-line bg-surface p-5 md:p-6">
          <Bone className="h-5 w-1/2" />
          <Bone className="h-4 w-1/3" />
          <Bone className="h-24 w-full" />
        </div>
      ))}
    </div>
  );
}
