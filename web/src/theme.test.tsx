import { act, renderHook } from "@testing-library/react";
import { beforeEach, expect, test, vi } from "vitest";
import css from "./style.css?raw";
import { useTheme } from "./theme";

const LIGHT = css.slice(css.indexOf("@theme"), css.indexOf(".dark {"));
const DARK = css.slice(css.indexOf(".dark {"), css.indexOf("@layer base"));
const colours = (block: string) =>
  Object.fromEntries([...block.matchAll(/--color-([\w-]+): (#\w{6})/g)].map(([, name, value]) => [name, value]));
const THEMES = { light: colours(LIGHT), dark: { ...colours(LIGHT), ...colours(DARK) } };

function luminance(colour: string): number {
  const [r, g, b] = [1, 3, 5]
    .map((at) => parseInt(colour.slice(at, at + 2), 16) / 255)
    .map((value) => (value <= 0.04045 ? value / 12.92 : ((value + 0.055) / 1.055) ** 2.4));
  return 0.2126 * r + 0.7152 * g + 0.0722 * b;
}

function contrast(one: string, other: string): number {
  const [dark, light] = [luminance(one), luminance(other)].sort((a, b) => a - b);
  return (light + 0.05) / (dark + 0.05);
}

const PAGES = ["canvas", "surface", "subtle"];
const TEXT: [string, string[]][] = [
  ["ink", [...PAGES, "active", "good-bg", "warn-bg", "bad-bg"]],
  ["muted", [...PAGES, "active"]],
  ["link", [...PAGES, "warn-bg"]],
  ["bad", [...PAGES, "bad-bg"]],
  ["good", ["good-bg", "surface"]],
  ["warn", ["warn-bg", "surface"]],
  ["on-primary", ["primary", "primary-hover"]],
  ["on-active", ["active"]],
  ["on-badge", ["badge"]],
  ["on-hero", ["hero", "hero-glow"]],
  ["hero-muted", ["hero", "hero-glow"]],
  ["badge", ["hero", "hero-glow"]],
];
const SHAPES: [string, string[]][] = [
  ["control", ["canvas", "surface"]],
  ["focus", PAGES],
  ["chart-applied-edge", ["surface"]],
  ["hero-on", ["hero", "hero-glow"]],
  ["chart-link", ["surface"]],
  ["chart-skipped", ["surface"]],
];

test.each(["light", "dark"] as const)("the %s theme has WCAG AA contrast", (theme) => {
  const colour = THEMES[theme];
  for (const [pairs, least] of [[TEXT, 4.5], [SHAPES, 3]] as const)
    for (const [name, backgrounds] of pairs)
      for (const background of backgrounds)
        expect(contrast(colour[name], colour[background]), `${name} on ${background}`).toBeGreaterThanOrEqual(least);
});

/** A computer whose own theme can change. */
function computer(matches: boolean) {
  const system = Object.assign(new EventTarget(), { matches });
  vi.stubGlobal("matchMedia", () => system);
  return (dark: boolean) => {
    system.matches = dark;
    act(() => void system.dispatchEvent(new Event("change")));
  };
}
const shown = () => document.documentElement.className;

beforeEach(() => {
  document.documentElement.className = "";
});

test("the theme follows the computer until the user chooses", () => {
  const change = computer(true);
  const { result, unmount } = renderHook(useTheme);
  expect(shown()).toBe("dark");
  change(false);
  expect(shown()).toBe("light");
  expect(document.cookie).not.toContain("antar_theme");

  act(() => result.current.toggle());
  expect(shown()).toBe("dark");
  change(false);
  expect(shown()).toBe("dark");
  unmount();
  renderHook(useTheme);
  expect(shown()).toBe("dark"); // after a reload too
});
