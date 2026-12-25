import { render, screen } from "@testing-library/react";
import { useLayoutEffect } from "react";
import { expect, test } from "vitest";
import { useConfigForm } from "./form";
import { LanguageProvider } from "./i18n";
import { CONFIG, STATE } from "./testing";

function Email({ email, edit }: { email: string; edit?: string }) {
  const state = { ...STATE, config: { ...CONFIG, email } };
  const { values, set } = useConfigForm(["email"], { state, onState: () => {} });
  // As early as an edit can be: the field is there, but effects have not run yet.
  useLayoutEffect(() => {
    if (edit) set({ email: edit });
  }, [edit]);
  return <p>{values.email}</p>;
}

test("an edit made as soon as a form appears is kept", () => {
  render(<Email email="old@example.com" edit="new@example.com" />, { wrapper: LanguageProvider });
  expect(screen.getByText("new@example.com")).toBeTruthy();
});

test("a form follows what the server stored", () => {
  const { rerender } = render(<Email email="old@example.com" />, { wrapper: LanguageProvider });
  rerender(<Email email="stored@example.com" />);
  expect(screen.getByText("stored@example.com")).toBeTruthy();
});
