// @vitest-environment jsdom
import { readFileSync } from "node:fs";

import { beforeEach, describe, expect, test } from "vitest";

import { applyTheme, HEADER_COLORS } from "./applyTheme";

function themeColor(scheme: string): string | undefined {
  return document.querySelector<HTMLMetaElement>(
    `meta[name="theme-color"][data-scheme="${scheme}"]`,
  )?.content;
}

describe("applyTheme", () => {
  beforeEach(() => {
    document.documentElement.removeAttribute("data-theme");
    document.head.innerHTML = `
      <meta name="theme-color" data-scheme="light" content="#000000" />
      <meta name="theme-color" data-scheme="dark" content="#1c1f22" />
      <meta name="theme-color" content="#abcdef" />
    `;
  });

  test.each(["light", "dark"] as const)("marks the document as %s", (theme) => {
    applyTheme(document, theme);

    expect(document.documentElement.getAttribute("data-theme")).toBe(theme);
  });

  test("paints the browser chrome in the chosen theme for either device scheme", () => {
    applyTheme(document, "dark");

    expect(themeColor("light")).toBe("#1c1f22");
    expect(themeColor("dark")).toBe("#1c1f22");
  });

  test("hands the choice back to the device for the system preference", () => {
    applyTheme(document, "dark");

    applyTheme(document, "system");

    expect(document.documentElement.hasAttribute("data-theme")).toBe(false);
    expect(themeColor("light")).toBe("#000000");
    expect(themeColor("dark")).toBe("#1c1f22");
  });

  test("leaves a theme-color tag without a scheme untouched", () => {
    applyTheme(document, "dark");

    expect(
      document.querySelector<HTMLMetaElement>('meta[name="theme-color"]:not([data-scheme])')
        ?.content,
    ).toBe("#abcdef");
  });
});

describe("header colours", () => {
  test("match the header token of the stylesheet", () => {
    const tokens = readFileSync("src/styles/tokens.css", "utf8");

    expect(tokens).toContain("--color-header-surface: light-dark(#000, #1c1f22);");
    expect(HEADER_COLORS).toEqual({ light: "#000000", dark: "#1c1f22" });
  });

  test("match the theme-color tags of index.html", () => {
    const html = readFileSync("index.html", "utf8").replace(/\s+/g, " ");

    expect(html).toContain(
      'data-scheme="light" media="(prefers-color-scheme: light)" content="#000000"',
    );
    expect(html).toContain(
      'data-scheme="dark" media="(prefers-color-scheme: dark)" content="#1c1f22"',
    );
  });

  test("the installed app splash uses the dark page surface", () => {
    const tokens = readFileSync("src/styles/tokens.css", "utf8");
    const manifest = JSON.parse(readFileSync("public/manifest.webmanifest", "utf8")) as {
      background_color: string;
    };

    expect(tokens).toContain("--color-surface: light-dark(#fff, #121416);");
    expect(manifest.background_color).toBe("#121416");
  });
});
