// @vitest-environment jsdom
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { ContextMenuProvider } from "../../contexts/ContextMenuContext";
import { ListCompletedMaterialsPage } from "./ListCompletedMaterialsPage";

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

const COMPLETED_PATH = "/api/v1/materials/completed";

function json(body: unknown, status = 200): Promise<Response> {
  return Promise.resolve(
    new Response(JSON.stringify(body), {
      status,
      headers: { "Content-Type": "application/json" },
    }),
  );
}

const NOTHING_FOUND = { statistics: [], next_token: null, total_count: 0 };

const FOUND = {
  statistics: [
    {
      material: {
        material_id: "11111111-1111-1111-1111-111111111111",
        title: "Схема-терапия Джеффри Янга",
        authors: "Мария Знание",
        pages: 30,
        material_type: "lecture",
        tags: [],
        link: null,
        added_at: "2026-01-01T00:00:00Z",
        is_outlined: true,
        started_at: "2026-01-02T00:00:00Z",
        completed_at: "2026-01-12T00:00:00Z",
        sort_key: "2026-01-01T00:00:00.000000$$1",
      },
      started_at: "2026-01-02",
      completed_at: "2026-01-02",
      duration: 1,
      lost_time: 0,
      total: 30,
      min_record: null,
      max_record: null,
      mean: 30,
      notes_count: 1,
      percent_completed: 100,
    },
  ],
  next_token: null,
  total_count: 1,
};

function stubFetch(failingPath?: string, completed: object = NOTHING_FOUND) {
  const fetchMock = vi.fn((request: Request) => {
    const path = new URL(request.url).pathname;
    if (path === failingPath) {
      return json({ detail: "The lookup is down" }, 500);
    }
    if (path === "/api/v1/materials/tags") {
      return json({ tags: [] });
    }
    if (path === "/api/v1/materials/authors") {
      return json({ authors: ["Knuth", "Кандель"] });
    }
    if (path === COMPLETED_PATH) {
      return json(completed);
    }
    return Promise.reject(new Error(`unexpected request: ${path}`));
  });
  vi.stubGlobal("fetch", fetchMock);
  return fetchMock;
}

function completedQueries(fetchMock: ReturnType<typeof stubFetch>): URLSearchParams[] {
  return fetchMock.mock.calls
    .map(([request]) => new URL(request.url))
    .filter((url) => url.pathname === COMPLETED_PATH)
    .map((url) => url.searchParams);
}

function renderPage(search = "") {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  return render(
    <QueryClientProvider client={client}>
      <MemoryRouter initialEntries={[`/materials/completed${search}`]}>
        <ContextMenuProvider>
          <ListCompletedMaterialsPage />
        </ContextMenuProvider>
      </MemoryRouter>
    </QueryClientProvider>,
  );
}

class NoopResizeObserver {
  observe() {}
  unobserve() {}
  disconnect() {}
}

beforeEach(() => {
  vi.stubGlobal("ResizeObserver", NoopResizeObserver);
});

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

describe("ListCompletedMaterialsPage outlined filter", () => {
  it("omits is_outlined when no filter is chosen", async () => {
    const fetchMock = stubFetch();

    renderPage();

    await waitFor(() => expect(completedQueries(fetchMock)).not.toHaveLength(0));
    expect(completedQueries(fetchMock).at(-1)?.has("is_outlined")).toBe(false);
  });

  it("passes is_outlined from the URL to the API", async () => {
    const fetchMock = stubFetch();

    renderPage("?is_outlined=false");

    await waitFor(() =>
      expect(completedQueries(fetchMock).at(-1)?.get("is_outlined")).toBe("false"),
    );
  });

  it("sends is_outlined=true after choosing Outlined only", async () => {
    const fetchMock = stubFetch();
    renderPage();
    await screen.findByLabelText("Outlined only");

    fireEvent.click(screen.getByLabelText("Outlined only"));

    await waitFor(() =>
      expect(completedQueries(fetchMock).at(-1)?.get("is_outlined")).toBe("true"),
    );
  });
});

describe("ListCompletedMaterialsPage search", () => {
  it("passes the title and the author from the URL to the API", async () => {
    const fetchMock = stubFetch();

    renderPage("?title_query=память+мозг&author=Кандель");

    await waitFor(() =>
      expect(completedQueries(fetchMock).at(-1)?.get("title_query")).toBe("память мозг"),
    );
    expect(completedQueries(fetchMock).at(-1)?.get("author")).toBe("Кандель");
    expect((await screen.findByLabelText<HTMLInputElement>("Title")).value).toBe("память мозг");
    expect(screen.getByLabelText<HTMLInputElement>("Author").value).toBe("Кандель");
  });

  it("omits the empty title and author", async () => {
    const fetchMock = stubFetch();

    renderPage("?title_query=++&author=");

    await waitFor(() => expect(completedQueries(fetchMock)).not.toHaveLength(0));
    expect(completedQueries(fetchMock).at(-1)?.has("title_query")).toBe(false);
    expect(completedQueries(fetchMock).at(-1)?.has("author")).toBe(false);
  });

  it("searches by the typed title and author", async () => {
    const fetchMock = stubFetch();
    renderPage();

    fireEvent.change(await screen.findByLabelText("Title"), { target: { value: " rust " } });
    fireEvent.change(screen.getByLabelText("Author"), { target: { value: "Knuth" } });

    await waitFor(() =>
      expect(completedQueries(fetchMock).at(-1)?.get("title_query")).toBe("rust"),
    );
    expect(completedQueries(fetchMock).at(-1)?.get("author")).toBe("Knuth");
  });

  const marked = () => [...document.querySelectorAll("mark")].map((mark) => mark.textContent);

  it("marks the title and the author the material was found by", async () => {
    stubFetch(undefined, { ...FOUND, title_match: "words" });
    renderPage("?title_query=янг+схема&author=знание");

    await screen.findByText("1 / 1");

    expect(marked()).toEqual(["Схема", "Янг", "Знание"]);
    expect(screen.queryByText(/showing similar titles/)).toBeNull();
  });

  it("says that the titles are only similar and marks the word alike", async () => {
    stubFetch(undefined, { ...FOUND, title_match: "similar" });
    renderPage("?title_query=тирапия");

    expect(await screen.findByText("No exact matches, showing similar titles")).toBeTruthy();
    expect(marked()).toEqual(["терапия"]);
  });

  it("does not promise similar titles when nothing is found", async () => {
    stubFetch(undefined, { ...NOTHING_FOUND, title_match: "similar" });
    renderPage("?title_query=вязание");

    await screen.findByText(/No completed materials found/);

    expect(screen.queryByText(/showing similar titles/)).toBeNull();
  });

  it("suggests every author", async () => {
    stubFetch();
    renderPage();

    fireEvent.focus(await screen.findByLabelText("Author"));

    await waitFor(() => {
      const options = screen.getAllByRole("option");
      expect(options.map((option) => option.textContent)).toEqual(["Knuth", "Кандель"]);
    });
  });

  it.each(["/api/v1/materials/authors", "/api/v1/materials/tags"])(
    "lists the materials when %s fails",
    async (path) => {
      stubFetch(path);
      renderPage();

      expect((await screen.findByRole("alert")).textContent).toContain("Suggestions unavailable");
      expect(screen.getByLabelText("Title")).toBeTruthy();
      expect(await screen.findByText(/No completed materials found/)).toBeTruthy();
    },
  );
});
