// @vitest-environment jsdom
import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, describe, expect, test } from "vitest";

import { chooseTheme } from "../../test/theme";
import { ThemeSync } from "../../theme/ThemeSync";
import { THEME_STORAGE_KEY } from "../../theme/themePreference";
import { SystemSettingsPage } from "./SystemSettingsPage";

function renderPage() {
  return render(
    <>
      <ThemeSync />
      <SystemSettingsPage />
    </>,
  );
}

describe("SystemSettingsPage", () => {
  afterEach(() => {
    chooseTheme("system");
    cleanup();
    localStorage.clear();
  });

  test("offers the three themes with the system one chosen by default", () => {
    renderPage();

    expect(screen.getByRole("group", { name: "Theme" })).toBeTruthy();
    expect(screen.getAllByRole<HTMLInputElement>("radio").map((radio) => radio.value)).toEqual([
      "system",
      "light",
      "dark",
    ]);
    expect(screen.getByRole<HTMLInputElement>("radio", { name: "System" }).checked).toBe(true);
    expect(screen.getByRole("status").textContent).toBe("Follows the device setting, now light.");
  });

  test("choosing a theme saves it and applies it to the document", () => {
    renderPage();

    fireEvent.click(screen.getByRole("radio", { name: "Dark" }));

    expect(screen.getByRole<HTMLInputElement>("radio", { name: "Dark" }).checked).toBe(true);
    expect(localStorage.getItem(THEME_STORAGE_KEY)).toBe("dark");
    expect(document.documentElement.getAttribute("data-theme")).toBe("dark");
    expect(screen.getByRole("status").textContent).toBe("Saved in this browser only.");
  });

  test("going back to the system theme removes the override from the document", () => {
    renderPage();
    fireEvent.click(screen.getByRole("radio", { name: "Light" }));

    fireEvent.click(screen.getByRole("radio", { name: "System" }));

    expect(localStorage.getItem(THEME_STORAGE_KEY)).toBe("system");
    expect(document.documentElement.hasAttribute("data-theme")).toBe(false);
  });
});
