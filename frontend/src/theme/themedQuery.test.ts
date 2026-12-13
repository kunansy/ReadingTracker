import { describe, expect, test } from "vitest";

import { keepAcrossThemeSwitch } from "./themedQuery";

const PREVIOUS = "previous picture";

describe("keepAcrossThemeSwitch", () => {
  test("keeps the previous data when only the theme differs", () => {
    const placeholder = keepAcrossThemeSwitch<string>(["graphic", { lastDays: 7 }, "dark"]);

    expect(placeholder(PREVIOUS, { queryKey: ["graphic", { lastDays: 7 }, "light"] })).toBe(
      PREVIOUS,
    );
  });

  test("drops the previous data when another part of the key differs", () => {
    const placeholder = keepAcrossThemeSwitch<string>(["graphic", { lastDays: 30 }, "light"]);

    expect(
      placeholder(PREVIOUS, { queryKey: ["graphic", { lastDays: 7 }, "light"] }),
    ).toBeUndefined();
  });

  test("drops the previous data of a query with a different key shape", () => {
    const placeholder = keepAcrossThemeSwitch<string>(["graphic", "light"]);

    expect(placeholder(PREVIOUS, { queryKey: ["graphic", "extra", "light"] })).toBeUndefined();
  });

  test("has nothing to keep on the first load", () => {
    const placeholder = keepAcrossThemeSwitch<string>(["graphic", "light"]);

    expect(placeholder(undefined, undefined)).toBeUndefined();
  });
});
