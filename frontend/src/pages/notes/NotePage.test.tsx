// @vitest-environment jsdom
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { cleanup, render, screen, within } from "@testing-library/react";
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

const NO_LINKS = { link_to: null, links_from: [], next_token: null, total_count: 0 };

type Reply = { status: number; body: unknown };
const NO_SIMILAR: Reply = { status: 200, body: { items: [] } };
const NO_POSSIBLE: Reply = { status: 200, body: { items: [] } };

function stubFetch(
  note: { tags: string[]; link_id: string | null; links_count?: number },
  links: object = NO_LINKS,
  similar: Reply = NO_SIMILAR,
  possible: Reply = NO_POSSIBLE,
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
      if (path === "/api/v1/notes/possible-links") {
        return json(possible.body, possible.status);
      }
      if (path === "/api/v1/notes/links-network") {
        return Promise.resolve(new Response("<html></html>", { status: 200 }));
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
  const LINKING_ID = "3e4fc59d-5313-4615-9290-e8668abe2fc2";

  function linksReply(nextToken: string | null = null) {
    return {
      link_to: { note_id: LINKED_NOTE_ID, info: "target note" },
      links_from: [{ note_id: LINKING_ID, info: "source note" }],
      next_token: nextToken,
      total_count: 1,
    };
  }

  it("draws the linked note on the left and the notes linking here on the right", async () => {
    stubFetch({ tags: [], link_id: LINKED_NOTE_ID }, linksReply());
    renderPage();

    const linkTo = await screen.findByRole("link", { name: "Linked note: target note" });
    const linkFrom = await screen.findByRole("link", { name: "Note linking here: source note" });

    expect(linkTo.getAttribute("href")).toBe(`/notes/${LINKED_NOTE_ID}`);
    expect(linkFrom.getAttribute("href")).toBe(`/notes/${LINKING_ID}`);
    expect(linkTo.closest(".note-frame__side--to")).toBeTruthy();
    expect(linkFrom.closest(".note-frame__side--from")).toBeTruthy();
    for (const link of [linkTo, linkFrom]) {
      expect(link.querySelectorAll('svg[aria-hidden="true"]')).toHaveLength(1);
      expect(link.querySelector("img")).toBeNull();
    }
  });

  it("offers no order and no paging when the links fit one page", async () => {
    stubFetch({ tags: [], link_id: LINKED_NOTE_ID }, linksReply());
    renderPage();

    await screen.findByRole("link", { name: "Note linking here: source note" });

    expect(screen.queryByRole("button", { name: /order/i })).toBeNull();
    expect(screen.queryByRole("button", { name: /linking notes/i })).toBeNull();
  });

  it("pages the notes linking here once with one pager", async () => {
    stubFetch({ tags: [], link_id: LINKED_NOTE_ID }, linksReply("token"));
    renderPage();

    const next = await screen.findByRole("button", { name: "Next linking notes" });

    expect(screen.getAllByRole("button", { name: "Next linking notes" })).toHaveLength(1);
    expect(next.closest(".note-frame__side--from")).toBeTruthy();
    expect(
      screen.getByRole<HTMLButtonElement>("button", { name: "Previous linking notes" }).disabled,
    ).toBe(true);
    expect(screen.queryByRole("button", { name: /order/i })).toBeNull();
  });
});

describe("NotePage links graph", () => {
  it("shows the graph of a linked note", async () => {
    stubFetch({ tags: [], link_id: LINKED_NOTE_ID });
    renderPage();

    const graph = await screen.findByTitle("Note links network");

    expect(graph.classList.contains("note-network")).toBe(true);
    expect(screen.getByRole("heading", { name: "Links graph" })).toBeTruthy();
  });

  it("shows the graph of a note other notes link to", async () => {
    stubFetch({ tags: [], link_id: null, links_count: 2 });
    renderPage();

    expect(await screen.findByTitle("Note links network")).toBeTruthy();
  });

  it("hides the graph of a note without links", async () => {
    stubFetch({ tags: [], link_id: null });
    renderPage();

    await screen.findByText("Note number: 1");

    expect(screen.queryByRole("heading", { name: "Links graph" })).toBeNull();
    expect(screen.queryByTitle("Note links network")).toBeNull();
  });
});

describe("NotePage notes sharing tags", () => {
  const SHARING_ID = "6b7fc59d-5313-4615-9290-e8668abe2fc5";

  it("lists the notes sharing tags with the shared tags", async () => {
    stubFetch({ tags: ["a", "b"], link_id: null }, NO_LINKS, NO_SIMILAR, {
      status: 200,
      body: {
        items: [
          {
            note_id: SHARING_ID,
            material_id: MATERIAL_ID,
            title: null,
            content: "shares a tag",
            tags: ["b", "z"],
          },
        ],
      },
    });
    renderPage();

    const section = await screen.findByRole("region", { name: "Notes sharing tags" });
    const link = within(section).getByRole("link", { name: "«Material»" });

    expect(link.getAttribute("href")).toBe(`/notes/${SHARING_ID}`);
    expect(within(section).getByText("#b")).toBeTruthy();
    expect(within(section).queryByText("#z")).toBeNull();
    expect(within(section).getByText("shares a tag")).toBeTruthy();
    expect(within(section).queryByRole("button", { name: /^Link to/ })).toBeNull();
    expect(link.getAttribute("target")).toBeNull();
    const fetchMock = vi.mocked(globalThis.fetch);
    const possibleUrl = fetchMock.mock.calls
      .map(([request]) => new URL((request as Request).url))
      .find((url) => url.pathname === "/api/v1/notes/possible-links");
    expect(possibleUrl?.searchParams.get("limit")).toBe("20");
  });

  it("shows nothing when no note shares a tag", async () => {
    stubFetch({ tags: ["a"], link_id: null });
    renderPage();

    await screen.findByText("Note number: 1");
    await new Promise((resolve) => setTimeout(resolve, 0));

    expect(screen.queryByRole("heading", { name: "Notes sharing tags" })).toBeNull();
  });

  it("says so when the notes sharing tags cannot be loaded", async () => {
    stubFetch({ tags: ["a"], link_id: null }, NO_LINKS, NO_SIMILAR, {
      status: 500,
      body: { detail: "Database error" },
    });
    renderPage();

    const alert = await screen.findByText(/Notes sharing tags error/);

    expect(alert.getAttribute("role")).toBe("alert");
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

    expect(screen.getByRole("list", { name: "Similar notes" })).toBeTruthy();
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
