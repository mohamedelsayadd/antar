import { cleanup } from "@testing-library/react";
import { afterEach, vi } from "vitest";

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
  for (const name of ["lang", "theme", "days"]) document.cookie = `antar_${name}=; path=/; max-age=0`;
});
