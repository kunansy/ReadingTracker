import { readFileSync } from "node:fs";
import { fileURLToPath } from "node:url";

import type { BrowserContext, Page, Route } from "@playwright/test";

import { ACHIEVEMENTS, mockAnalytics } from "./analyticsMocks";

type Schema = {
  $ref?: string;
  type?: string;
  format?: string;
  enum?: unknown[];
  const?: unknown;
  anyOf?: Schema[];
  items?: Schema;
  properties?: Record<string, Schema>;
  additionalProperties?: Schema | boolean;
  minimum?: number;
};

type Operation = {
  responses: Record<string, { content?: Record<string, { schema?: Schema }> }>;
};

type OpenApi = {
  paths: Record<string, Record<string, Operation>>;
  components: { schemas: Record<string, Schema> };
};

type Context = { prop: string; index: number; contents: readonly string[] };

const ITEMS_PER_LIST = 3;
const REF_PREFIX = "#/components/schemas/";
const AWARD_PATH = "/api/v1/system/achievements/award";

const TITLES = [
  "Designing Data-Intensive Applications: The Big Ideas Behind Reliable, Scalable, and Maintainable Systems",
  "Чистая архитектура",
  "SICP",
];
const AUTHORS = ["Martin Kleppmann", "Роберт Мартин", "Harold Abelson, Gerald Jay Sussman"];
const TAGS = ["architecture", "databases", "распределённые-системы"];
const FENCE = "```";
/** A note of every kind of block: text, a poem in a quote, code and formulas. */
export const NOTE_SOURCE = String.raw`**"Replication"** keeps a copy -> on several machines, see vector<int>
The second line, x^2 and $a_1 * b_2 * c$, it costs $5 and $10

> Мороз и солнце; день чудесный!
> Ещё ты дремлешь, друг прелестный —
>
> – Пора, красавица, "проснись"
> > – Не сейчас

${FENCE}python
# A comment, "a string" and 42
def log(position: int = 42) -> str:
    return "a" if position ^ 2 else "a_very_long_identifier_without_a_single_break_opportunity_" * 100
${FENCE}

$$
\int_0^\infty e^{-x} dx = \sum_{n=1}^{\infty} \frac{1}{2^n} * \text{a formula that is far wider than a phone and than the column of a note on a monitor}
$$

$$
\begin{aligned} f(x) &= \mathbb{R} \\ g &= \begin{cases} \mathbf{v} & x > 0 \\ \boxed{0} & \text{иначе} \end{cases} \end{aligned}
$$`;
const CONTENTS = [
  "Replication keeps a copy of the same data on several machines. See https://example.com/a/very/long/path/that/does/not/contain/any/break/opportunities/at/all?query=parameter&another=value for details.",
  "**Leader-based** replication: every write goes to the leader. `SELECT pg_current_wal_lsn()` shows the position.\n\n- followers apply the log\n- reads may be stale\n\n> A quote of the author\n> on two lines",
  "Short note.",
];

// What the search has found the notes by; the first two are in CONTENTS.
const MATCHED_WORDS = ["Replication", "replication", "atoms"];

const CONTENT_PROPS = ["content", "note_content", "question", "answer"];

const SVG = `<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 800 400"><rect width="800" height="400" fill="#eef"/><polyline points="0,350 200,200 400,260 600,90 800,140" fill="none" stroke="#004E7C" stroke-width="6"/></svg>`;
const SVG_BASE64 = Buffer.from(SVG).toString("base64");
const GRAPH_HTML = `<!doctype html><html><body style="margin:0;font-family:sans-serif"><div style="height:100vh;display:grid;place-items:center;background:#f4f4f4">notes graph</div></body></html>`;

const openapi = JSON.parse(
  readFileSync(fileURLToPath(new URL("../../openapi.json", import.meta.url)), "utf8"),
) as OpenApi;

function pick<T>(values: readonly T[], index: number): T {
  const value = values[index % values.length];
  if (value === undefined) {
    throw new Error("Cannot pick from an empty list");
  }
  return value;
}

function hash(text: string): number {
  let value = 0;
  for (const char of text) {
    value = (value * 31 + char.charCodeAt(0)) >>> 0;
  }
  return value;
}

/** The same kind and index always give the same id, so ids agree across endpoints. */
export function mockUuid(kind: string, index: number): string {
  const head = hash(kind).toString(16).padStart(8, "0");
  const tail = (index + 1).toString(16).padStart(12, "0");
  return `${head}-0000-4000-8000-${tail}`;
}

function uuidKind(prop: string): string {
  return prop.replace(/_ids?$/, "") || "material";
}

function mockString(schema: Schema, ctx: Context): string {
  const { prop, index } = ctx;
  if (schema.format === "uuid") {
    return mockUuid(uuidKind(prop), index);
  }
  if (schema.format === "date") {
    return `2026-11-${String(index + 10).padStart(2, "0")}`;
  }
  if (schema.format === "date-time") {
    return `2026-11-${String(index + 10).padStart(2, "0")}T09:30:00Z`;
  }
  if (schema.format === "uri") {
    return "https://example.com/books/designing-data-intensive-applications";
  }
  if (prop === "image") {
    return SVG_BASE64;
  }
  if (prop === "iframe_srcdoc") {
    return GRAPH_HTML;
  }
  if (prop.includes("title")) {
    return pick(TITLES, index);
  }
  if (prop.includes("author")) {
    return pick(AUTHORS, index);
  }
  if (prop.includes("matched_word")) {
    return pick(MATCHED_WORDS, index);
  }
  if (CONTENT_PROPS.includes(prop)) {
    return pick(ctx.contents, index);
  }
  if (prop.includes("tag")) {
    return pick(TAGS, index);
  }
  if (prop === "username") {
    return "reader";
  }
  return `${prop} ${index + 1}`;
}

function mockValue(schema: Schema, ctx: Context): unknown {
  if (schema.$ref) {
    const target = openapi.components.schemas[schema.$ref.slice(REF_PREFIX.length)];
    return target ? mockValue(target, ctx) : null;
  }
  if (schema.const !== undefined) {
    return schema.const;
  }
  if (schema.enum) {
    return pick(schema.enum, ctx.index);
  }
  if (schema.anyOf) {
    const concrete = schema.anyOf.find((option) => option.type !== "null");
    return concrete ? mockValue(concrete, ctx) : null;
  }
  switch (schema.type) {
    case "string":
      return mockString(schema, ctx);
    case "integer":
      return Math.max(schema.minimum ?? 0, 12 + ctx.index * 37);
    case "number":
      return 42.5 + ctx.index * 10;
    case "boolean":
      return ctx.prop !== "is_deleted" && ctx.index % 2 === 0;
    case "array":
      return Array.from({ length: ITEMS_PER_LIST }, (_, index) =>
        mockValue(schema.items ?? {}, { ...ctx, index }),
      );
    case "object":
      return mockObject(schema, ctx);
    default:
      return null;
  }
}

function mockObject(schema: Schema, ctx: Context): Record<string, unknown> {
  const fields = Object.entries(schema.properties ?? {}).map(([prop, child]): [string, unknown] => [
    prop,
    mockValue(child, { ...ctx, prop }),
  ]);
  const extra = schema.additionalProperties;
  if (typeof extra !== "object") {
    return Object.fromEntries(fields);
  }
  const keyed = Array.from({ length: ITEMS_PER_LIST }, (_, index): [string, unknown] => [
    mockUuid("material", index),
    mockValue(extra, { ...ctx, index }),
  ]);
  return Object.fromEntries([...fields, ...keyed]);
}

function matchOperation(method: string, pathname: string): Operation | undefined {
  const exact = openapi.paths[pathname]?.[method];
  if (exact) {
    return exact;
  }
  const segments = pathname.split("/");
  for (const [template, operations] of Object.entries(openapi.paths)) {
    const parts = template.split("/");
    const isMatch =
      parts.length === segments.length &&
      parts.every((part, i) => part.startsWith("{") || part === segments[i]);
    if (isMatch && operations[method]) {
      return operations[method];
    }
  }
  return undefined;
}

async function fulfill(route: Route, contents: readonly string[]): Promise<void> {
  const request = route.request();
  const url = new URL(request.url());
  const pathname = url.pathname;
  const analytics = request.method() === "GET" ? mockAnalytics(url) : undefined;
  if (analytics !== undefined) {
    await route.fulfill({ status: 200, json: analytics });
    return;
  }
  if (pathname === AWARD_PATH) {
    await route.fulfill({ status: 200, json: ACHIEVEMENTS });
    return;
  }
  const operation = matchOperation(request.method().toLowerCase(), pathname);
  if (!operation) {
    await route.fulfill({ status: 404, json: { detail: `no mock for ${pathname}` } });
    return;
  }
  const status = Object.keys(operation.responses).find((code) => code.startsWith("2")) ?? "200";
  const content = operation.responses[status]?.content ?? {};
  if (content["text/html"]) {
    await route.fulfill({ status: 200, contentType: "text/html", body: GRAPH_HTML });
    return;
  }
  const schema = content["application/json"]?.schema;
  if (!schema) {
    await route.fulfill({ status: Number(status), body: "" });
    return;
  }
  await route.fulfill({
    status: Number(status),
    json: mockValue(schema, { prop: "", index: 0, contents }),
  });
}

/**
 * Answers every API call with data generated from the OpenAPI schema; a context covers new tabs.
 * The notes and the cards take their texts from `contents`.
 */
export async function mockApi(
  page: Page | BrowserContext,
  contents: readonly string[] = CONTENTS,
): Promise<void> {
  await page.route("**/api/**", (route) => fulfill(route, contents));
  await page.route("https://speller.yandex.net/**", (route) => route.fulfill({ json: [] }));
}
