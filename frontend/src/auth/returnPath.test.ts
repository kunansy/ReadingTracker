import { describe, expect, it } from "vitest";

import { returnPath } from "./returnPath";

describe("returnPath", () => {
  it.each([
    ["/notes", "/notes"],
    ["/notes?material_id=42", "/notes?material_id=42"],
    ["/materials/completed/018e9dbe", "/materials/completed/018e9dbe"],
    ["/system", "/system"],
    ["/system/backups", "/system/backups"],
  ])("keeps the in-app path %s", (from, expected) => {
    expect(returnPath({ from })).toBe(expected);
  });

  it.each([
    ["/system/backup"],
    ["/system/restore"],
    ["/system/restore/"],
    ["/System/Restore"],
    ["/SYSTEM/BACKUP?x=1"],
    ["/Login"],
    ["/system/restore?confirm=1"],
    ["/system/backup#top"],
    ["/login"],
    ["/login?next=1"],
  ])("replaces %s by the home page", (from) => {
    expect(returnPath({ from })).toBe("/");
  });

  it.each([
    ["https://evil.test/"],
    ["//evil.test/path"],
    ["notes"],
    [""],
    [42],
    [null],
    [undefined],
  ])("replaces the unsafe target %j by the home page", (from) => {
    expect(returnPath({ from })).toBe("/");
  });

  it.each([[null], [undefined], ["/notes"], [{}], [{ to: "/notes" }]])(
    "opens the home page for the router state %j",
    (state) => {
      expect(returnPath(state)).toBe("/");
    },
  );
});
