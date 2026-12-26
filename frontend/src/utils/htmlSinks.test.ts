import { describe, expect, test } from "vitest";

const SOURCES = import.meta.glob<string>("../**/*.{ts,tsx}", {
  query: "?raw",
  import: "default",
  eager: true,
});

const SINK = /dangerouslySetInnerHTML=\{\{\s*__html:\s*([^}]*)\}\}/g;
function sinks(): { file: string; html: string }[] {
  return Object.entries(SOURCES)
    .filter(([file]) => !file.includes(".test."))
    .flatMap(([file, source]) =>
      Array.from(source.matchAll(SINK), (match) => ({ file, html: match[1] ?? "" })),
    );
}

describe("raw HTML in the pages", () => {
  test("is set in one component only", () => {
    expect(sinks()).toEqual([{ file: "../components/NoteContent.tsx", html: "html " }]);
  });

  test("comes there from parseMarkdown, which sanitizes it", () => {
    const component = SOURCES["../components/NoteContent.tsx"];
    const hook = SOURCES["../hooks/useNoteHtml.ts"]?.replace(/\s+/g, " ") ?? "";
    const returned = Array.from(hook.matchAll(/return (\w+)/g), ([, name]) => name);

    expect(component).toContain("const html = useNoteHtml(");
    expect(returned).toEqual(["useMemo", "plain", "parseMarkdown"]);
    expect(hook).toContain("const plain = useMemo( () => parseMarkdown(");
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
