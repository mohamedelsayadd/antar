import { createContext, type ReactNode, useContext, useLayoutEffect, useState } from "react";
import { saveChoice, savedChoice } from "./cookie";
import ar from "./ar.json";
import en from "./en.json";

export type Language = "en" | "ar";
export type Key = keyof typeof en;
type Translate = (key: Key, values?: Record<string, string | number>) => string;

const DICTIONARIES: Record<Language, Record<Key, string>> = { en, ar };

export function savedLanguage(): Language {
  return savedChoice("lang", ["en", "ar"]) ?? (navigator.language.startsWith("ar") ? "ar" : "en");
}

const Context = createContext<{ language: Language; setLanguage: (language: Language) => void } | null>(null);

export function LanguageProvider({ children }: { children: ReactNode }) {
  const [language, setLanguage] = useState(savedLanguage);
  useLayoutEffect(() => {
    document.documentElement.lang = language;
    document.documentElement.dir = language === "ar" ? "rtl" : "ltr";
    document.title = DICTIONARIES[language]["app.title"];
    saveChoice("lang", language);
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

  const locale = language === "ar" ? "ar-EG-u-nu-latn" : "en-GB"; // the texts use the digits 0-9 too

  function date(iso: string): string {
    return new Intl.DateTimeFormat(locale, { dateStyle: "medium", timeStyle: "short" }).format(new Date(iso));
  }

  /** For a day without a time. At noon it is the same day in every timezone and on days when the clock changes. */
  function day(date: string, format: Intl.DateTimeFormatOptions): string {
    return new Intl.DateTimeFormat(locale, format).format(new Date(`${date}T12:00`));
  }

  return { language, setLanguage, t, fromCode, date, day };
}
