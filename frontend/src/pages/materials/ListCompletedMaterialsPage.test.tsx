// @vitest-environment jsdom
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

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

function stubFetch(failingPath?: string) {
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
      return json({ statistics: [], next_token: null, total_count: 0 });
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
        <ListCompletedMaterialsPage />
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
