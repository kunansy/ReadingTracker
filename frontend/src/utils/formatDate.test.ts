import { describe, expect, test } from "vitest";

import { formatDate, formatDateTime } from "./formatDate";

describe("formatDateTime", () => {
  test("shows a UTC instant in the given time zone", () => {
    expect(formatDateTime("2026-01-02T03:04:05Z", "UTC")).toBe("2026-01-02 03:04:05");
    expect(formatDateTime("2026-01-02T03:04:05Z", "Asia/Tokyo")).toBe("2026-01-02 12:04:05");
  });

  test("drops the fraction of a second", () => {
    expect(formatDateTime("2026-01-02T03:04:05.000678Z", "UTC")).toBe("2026-01-02 03:04:05");
  });

  test("returns the value as is when it is not a date", () => {
    expect(formatDateTime("soon", "UTC")).toBe("soon");
  });
});

describe("formatDate", () => {
  test("gives the day the instant falls on in the given time zone", () => {
    expect(formatDate("2026-01-02T23:30:00Z", "UTC")).toBe("2026-01-02");
    expect(formatDate("2026-01-02T23:30:00Z", "Asia/Tokyo")).toBe("2026-01-03");
  });

  test("returns the value as is when it is not a date", () => {
    expect(formatDate("", "UTC")).toBe("");
  });
});
