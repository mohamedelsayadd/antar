import { createContext, type ReactNode, useContext, useLayoutEffect, useState } from "react";
import ar from "./ar.json";
import en from "./en.json";

export type Language = "en" | "ar";
export type Key = keyof typeof en;
type Translate = (key: Key, values?: Record<string, string | number>) => string;

const DICTIONARIES: Record<Language, Record<Key, string>> = { en, ar };
const YEAR = 60 * 60 * 24 * 365;

/** A cookie, because localStorage is lost when Antar starts on another port. */
export function savedLanguage(): Language {
  const saved = /(?:^|; )antar_lang=(en|ar)/.exec(document.cookie)?.[1];
  return (saved as Language) ?? (navigator.language.startsWith("ar") ? "ar" : "en");
}

const Context = createContext<{ language: Language; setLanguage: (language: Language) => void } | null>(null);

export function LanguageProvider({ children }: { children: ReactNode }) {
  const [language, setLanguage] = useState(savedLanguage);
  useLayoutEffect(() => {
    document.documentElement.lang = language;
    document.documentElement.dir = language === "ar" ? "rtl" : "ltr";
    document.title = DICTIONARIES[language]["app.title"];
    document.cookie = `antar_lang=${language}; path=/; max-age=${YEAR}; SameSite=Strict`;
  }, [language]);
  return <Context value={{ language, setLanguage }}>{children}</Context>;
}

export function useLanguage() {
  const { language, setLanguage } = useContext(Context)!;
  const dictionary = DICTIONARIES[language];
  const t: Translate = (key, values = {}) =>
    dictionary[key].replace(/\{(\w+)\}/g, (_, name: string) => String(values[name] ?? ""));

  /** Text for a code from the backend, or undefined if there is none. */
  function fromCode(group: "error" | "guard" | "reason", code: string, value = ""): string | undefined {
    const key = `${group}.${code.replaceAll(" ", "_")}`;
    return key in dictionary ? t(key as Key, { value }) : undefined;
  }

  function date(iso: string): string {
    const locale = language === "ar" ? "ar-EG" : "en-GB";
    return new Intl.DateTimeFormat(locale, { dateStyle: "medium", timeStyle: "short" }).format(new Date(iso));
  }

  return { language, setLanguage, t, fromCode, date };
}
