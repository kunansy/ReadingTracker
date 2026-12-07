import { describe, expect, test } from "vitest";

const SOURCES = import.meta.glob<string>("../**/*.{ts,tsx}", {
  query: "?raw",
  import: "default",
  eager: true,
});

const SINK = /dangerouslySetInnerHTML=\{\{\s*__html:\s*([^}]*)\}\}/g;
const SANITIZED = /^parseMarkdown\([^()]*\)\s*$/;

function sinks(): { file: string; html: string }[] {
  return Object.entries(SOURCES)
    .filter(([file]) => !file.includes(".test."))
    .flatMap(([file, source]) =>
      Array.from(source.matchAll(SINK), (match) => ({ file, html: match[1] ?? "" })),
    );
}

describe("raw HTML in the pages", () => {
  test("is found by this guard at all", () => {
    expect(sinks().length).toBeGreaterThanOrEqual(6);
  });

  test("always comes from parseMarkdown, which sanitizes it", () => {
    const unsanitized = sinks().filter(({ html }) => !SANITIZED.test(html));

    expect(unsanitized).toEqual([]);
  });

  test("is set nowhere through the DOM directly", () => {
    const direct = Object.entries(SOURCES)
      .filter(
        ([file, source]) => !file.includes(".test.") && /\.(inner|outer)HTML\s*=/.test(source),
      )
      .map(([file]) => file);

    expect(direct).toEqual([]);
  });
});
