// @vitest-environment jsdom
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { cleanup, render, screen } from "@testing-library/react";
import { MemoryRouter, Route, Routes } from "react-router-dom";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { NotePage } from "./NotePage";

vi.mock("../../api/client", async (importOriginal) => {
  const actual = await importOriginal<typeof import("../../api/client")>();
  const { default: createClient } = await import("openapi-fetch");
  return {
    ...actual,
    api: createClient<import("../../api/schema").paths>({
      baseUrl: "http://localhost",
      fetch: (request) => globalThis.fetch(request),
    }),
  };
});

const NOTE_ID = "018e9dbe-1d3d-7a5a-b437-9bfa65171b42";
const LINKED_NOTE_ID = "1c2fc59d-5313-4615-9290-e8668abe2fc0";
const MATERIAL_ID = "2d3fc59d-5313-4615-9290-e8668abe2fc1";

function json(body: unknown, status = 200): Promise<Response> {
  return Promise.resolve(
    new Response(JSON.stringify(body), { status, headers: { "Content-Type": "application/json" } }),
  );
}

const NO_LINKS = { link_to: null, links: [], next_token: null, page_size: 10 };

type SimilarReply = { status: number; body: unknown };
const NO_SIMILAR: SimilarReply = { status: 200, body: { items: [] } };

function stubFetch(
  note: { tags: string[]; link_id: string | null },
  links: object = NO_LINKS,
  similar: SimilarReply = NO_SIMILAR,
) {
  vi.stubGlobal(
    "fetch",
    vi.fn((request: Request) => {
      const path = new URL(request.url).pathname;
      if (path === `/api/v1/notes/${NOTE_ID}`) {
        return json({
          note: {
            note_id: NOTE_ID,
            material_id: MATERIAL_ID,
            title: null,
            content: "content",
            added_at: "2026-11-14T00:00:00",
            chapter: "1",
            page: 1,
            is_deleted: false,
            note_number: 1,
            links_count: 0,
            ...note,
          },
        });
      }
      if (path === "/api/v1/notes/links") {
        return json(links);
      }
      if (path === "/api/v1/notes/similar") {
        return json(similar.body, similar.status);
      }
      if (path === "/api/v1/notes/meta") {
        return json({
          titles: { [MATERIAL_ID]: "Material" },
          tags: [],
          material_types: {},
          material_notes: {},
        });
      }
      return json({ detail: "not stubbed" }, 404);
    }),
  );
}

function renderPage() {
  const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  render(
    <MemoryRouter initialEntries={[`/notes/${NOTE_ID}`]}>
      <QueryClientProvider client={qc}>
        <Routes>
          <Route path="/notes/:noteId" element={<NotePage />} />
        </Routes>
      </QueryClientProvider>
    </MemoryRouter>,
  );
}

beforeEach(() => {
  localStorage.clear();
});

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

describe("NotePage note references", () => {
  it("renders the tags and the linked note", async () => {
    stubFetch({ tags: ["a", "тег"], link_id: LINKED_NOTE_ID });
    renderPage();

    const tag = await screen.findByRole("link", { name: "#тег" });
    expect(tag.getAttribute("href")).toBe(`/notes?tags_query=${encodeURIComponent("тег")}`);
    expect(screen.getByRole("link", { name: "#a" })).toBeTruthy();
    const link = screen.getByRole("link", { name: `[[${LINKED_NOTE_ID}]]` });
    expect(link.getAttribute("href")).toBe(`/notes/${LINKED_NOTE_ID}`);
  });

  it("renders no references for a note without tags and link", async () => {
    stubFetch({ tags: [], link_id: null });
    renderPage();

    await screen.findByText("Note number: 1");

    expect(screen.queryByRole("link", { name: /^#/ })).toBeNull();
    expect(screen.queryByRole("link", { name: /^\[\[/ })).toBeNull();
  });
});

describe("NotePage note links", () => {
  it("draws the notes linked in both directions as named arrows", async () => {
    const linkingId = "3e4fc59d-5313-4615-9290-e8668abe2fc2";
    stubFetch(
      { tags: [], link_id: LINKED_NOTE_ID },
      {
        link_to: { note_id: LINKED_NOTE_ID, info: "target note" },
        links_from: [{ note_id: linkingId, info: "source note" }],
        next_token: null,
        page_size: 10,
      },
    );
    renderPage();

    const linkTo = await screen.findByRole("link", { name: "Linked note: target note" });
    const linkFrom = screen.getByRole("link", { name: "Note linking here: source note" });

    expect(linkTo.getAttribute("href")).toBe(`/notes/${LINKED_NOTE_ID}`);
    expect(linkFrom.getAttribute("href")).toBe(`/notes/${linkingId}`);
    for (const link of [linkTo, linkFrom]) {
      expect(link.querySelectorAll('svg[aria-hidden="true"]')).toHaveLength(1);
      expect(link.querySelector("img")).toBeNull();
    }
  });
});

describe("NotePage similar notes", () => {
  const SIMILAR_ID = "4f5fc59d-5313-4615-9290-e8668abe2fc3";
  const UNTITLED_ID = "5a6fc59d-5313-4615-9290-e8668abe2fc4";

  function similarNote(noteId: string, title: string | null, chapter: string) {
    return {
      note_id: noteId,
      material_id: MATERIAL_ID,
      title,
      content: `about the same as ${noteId}`,
      tags: [],
      chapter,
      page: 1,
    };
  }

  it("links the notes closest by meaning", async () => {
    stubFetch({ tags: [], link_id: null }, NO_LINKS, {
      status: 200,
      body: {
        items: [similarNote(SIMILAR_ID, "Titled", "2"), similarNote(UNTITLED_ID, null, "")],
      },
    });
    renderPage();

    const titled = await screen.findByRole("link", { name: "«Titled», chapter 2" });
    const untitled = await screen.findByRole("link", { name: "«Material»" });

    expect(screen.getByRole("heading", { name: "Similar notes" })).toBeTruthy();
    expect(titled.getAttribute("href")).toBe(`/notes/${SIMILAR_ID}`);
    expect(untitled.getAttribute("href")).toBe(`/notes/${UNTITLED_ID}`);
    expect(screen.getByText(`about the same as ${SIMILAR_ID}`)).toBeTruthy();
  });

  it("shows nothing when no note is similar", async () => {
    stubFetch({ tags: [], link_id: null });
    renderPage();

    await screen.findByText("Note number: 1");

    expect(screen.queryByRole("heading", { name: "Similar notes" })).toBeNull();
  });

  it("shows nothing when the search by meaning is off", async () => {
    stubFetch({ tags: [], link_id: null }, NO_LINKS, {
      status: 501,
      body: { detail: "The search by meaning is off" },
    });
    renderPage();

    await screen.findByText("Note number: 1");
    await new Promise((resolve) => setTimeout(resolve, 0));

    expect(screen.queryByRole("heading", { name: "Similar notes" })).toBeNull();
    expect(screen.queryByText(/Similar notes error/)).toBeNull();
  });

  it("says so when the similar notes cannot be loaded", async () => {
    stubFetch({ tags: [], link_id: null }, NO_LINKS, {
      status: 500,
      body: { detail: "Search error" },
    });
    renderPage();

    const alert = await screen.findByText(/Similar notes error/);

    expect(alert.getAttribute("role")).toBe("alert");
    expect(alert.textContent).toBe("Similar notes error: Search error");
  });
});
