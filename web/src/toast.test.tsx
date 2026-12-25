import { act, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, beforeEach, expect, test, vi } from "vitest";
import { LanguageProvider } from "./i18n";
import { ToastProvider, useToast } from "./toast";

function Buttons() {
  const toast = useToast();
  return (
    <>
      <button onClick={() => toast("Saved")}>good</button>
      <button onClick={() => toast("Failed", "bad")}>bad</button>
    </>
  );
}
const later = () => act(() => vi.advanceTimersByTimeAsync(5000));

beforeEach(() => {
  vi.useFakeTimers();
  render(
    <LanguageProvider>
      <ToastProvider>
        <Buttons />
      </ToastProvider>
    </LanguageProvider>,
  );
});
afterEach(() => void vi.useRealTimers());

test("a success leaves by itself, but not while it is read", async () => {
  fireEvent.click(screen.getByText("good"));
  fireEvent.mouseEnter(screen.getByText("Saved").parentElement!);
  await later();
  expect(screen.getByText("Saved")).toBeTruthy();
  fireEvent.mouseLeave(screen.getByText("Saved").parentElement!);
  await later();
  expect(screen.queryByText("Saved")).toBeNull();
});

test("a problem stays until it is closed", async () => {
  fireEvent.click(screen.getByText("bad"));
  await later();
  expect(screen.getByRole("alert").textContent).toBe("Failed");
  fireEvent.click(screen.getByRole("button", { name: "Close" }));
  expect(screen.queryByRole("alert")).toBeNull();
});
