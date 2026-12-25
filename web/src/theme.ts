import { useEffect, useState } from "react";
import { saveChoice, savedChoice } from "./cookie";

export type Theme = "light" | "dark";

const systemIsDark = () => window.matchMedia("(prefers-color-scheme: dark)");

/** What the user chose, or else what the computer uses. */
export function currentTheme(): Theme {
  return savedChoice("theme", ["light", "dark"]) ?? (systemIsDark().matches ? "dark" : "light");
}

export function showTheme(theme: Theme): void {
  document.documentElement.classList.remove("light", "dark");
  document.documentElement.classList.add(theme);
}

export function useTheme() {
  const [theme, setTheme] = useState(currentTheme);
  useEffect(() => showTheme(theme), [theme]);
  useEffect(() => {
    const system = systemIsDark();
    const follow = () => setTheme(currentTheme());
    system.addEventListener("change", follow);
    return () => system.removeEventListener("change", follow);
  }, []);

  function toggle() {
    const next = theme === "dark" ? "light" : "dark";
    saveChoice("theme", next);
    setTheme(next);
  }
  return { theme, toggle };
}
