// @vitest-environment jsdom
import { cleanup, fireEvent, render, screen, within } from "@testing-library/react";
import { afterEach, describe, expect, test } from "vitest";

import { MotionSync } from "../../motion/MotionSync";
import { MOTION_STORAGE_KEY } from "../../motion/motionPreference";
import { chooseMotion } from "../../test/motion";
import { chooseTheme } from "../../test/theme";
import { ThemeSync } from "../../theme/ThemeSync";
import { THEME_STORAGE_KEY } from "../../theme/themePreference";
import { SystemSettingsPage } from "./SystemSettingsPage";

function renderPage() {
  return render(
    <>
      <ThemeSync />
      <MotionSync />
      <SystemSettingsPage />
    </>,
  );
}

function radioValues(group: string): string[] {
  return within(screen.getByRole("group", { name: group }))
    .getAllByRole<HTMLInputElement>("radio")
    .map((radio) => radio.value);
}

describe("SystemSettingsPage", () => {
  afterEach(() => {
    chooseTheme("system");
    chooseMotion("calm");
    cleanup();
    localStorage.clear();
  });

  test("offers the three themes with the system one chosen by default", () => {
    renderPage();

    expect(screen.getByRole("group", { name: "Theme" })).toBeTruthy();
    expect(radioValues("Theme")).toEqual(["system", "light", "dark"]);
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

  test("offers the two motion tones below the theme with calm chosen by default", () => {
    renderPage();

    const groups = screen.getAllByRole("group").map((group) => group.querySelector("legend"));
    expect(groups.map((legend) => legend?.textContent)).toEqual(["Theme", "Motion"]);
    expect(radioValues("Motion")).toEqual(["calm", "playful"]);
    expect(screen.getByRole<HTMLInputElement>("radio", { name: "Calm" }).checked).toBe(true);
    expect(screen.getByRole("group", { name: "Motion" }).getAttribute("aria-describedby")).toBe(
      "settings-motion-hint",
    );
    expect(document.getElementById("settings-motion-hint")?.textContent).toBe(
      "Calm: quiet feedback, confetti only for big milestones.",
    );
  });

  test("choosing playful motion saves it, applies it to the document and explains it", () => {
    renderPage();

    fireEvent.click(screen.getByRole("radio", { name: "Playful" }));

    expect(screen.getByRole<HTMLInputElement>("radio", { name: "Playful" }).checked).toBe(true);
    expect(localStorage.getItem(MOTION_STORAGE_KEY)).toBe("playful");
    expect(document.documentElement.getAttribute("data-motion")).toBe("playful");
    expect(document.getElementById("settings-motion-hint")?.textContent).toBe(
      "Playful: confetti and a live streak flame on every action.",
    );
  });
});
