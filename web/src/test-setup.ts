import { cleanup } from "@testing-library/react";
import { afterEach, beforeEach, vi } from "vitest";

beforeEach(() => {
  sessionStorage.clear();
  window.location.hash = "";
  window.scrollTo = () => {};
});

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
  for (const name of ["lang", "theme", "days"]) document.cookie = `antar_${name}=; path=/; max-age=0`;
});
