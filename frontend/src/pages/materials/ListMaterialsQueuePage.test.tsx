// @vitest-environment jsdom
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { MemoryRouter, Route, Routes, useLocation } from "react-router-dom";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { ContextMenuProvider } from "../../contexts/ContextMenuContext";
import { AWARD_PATH, toastLines, withToaster } from "../../test/toaster";
import { factValues } from "../../test/facts";
import { ListMaterialsQueuePage } from "./ListMaterialsQueuePage";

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

const FIRST_ID = "11111111-1111-1111-1111-111111111111";
const SECOND_ID = "22222222-2222-2222-2222-222222222222";

function queueItem(materialId: string, title: string) {
  return {
    material_id: materialId,
    title,
    authors: "Author",
    pages: 100,
    material_type: "book",
    tags: [],
    link: null,
    added_at: "2026-01-01T00:00:00",
    is_outlined: false,
    started_at: null,
    completed_at: null,
    sort_key: "2026-01-01T00:00:00.000000$$1",
    expected_mean: 9.5,
    expected_duration: 11,
    expected_completion_date: "2026-02-11",
  };
}

const QUEUE_PATH = "/api/v1/materials/queue";

type QueuePageBody = {
  next_token: string | null;
  total_count: number;
  items: object[];
  title_match?: string | null;
};

const QUEUE_PAGE = {
  next_token: null,
  total_count: 2,
  items: [queueItem(FIRST_ID, "First"), queueItem(SECOND_ID, "Second")],
};

function json(body: unknown, status = 200): Promise<Response> {
  return Promise.resolve(
    new Response(JSON.stringify(body), {
      status,
      headers: { "Content-Type": "application/json" },
    }),
  );
}

function stubFetch(
  startStatus = 204,
  queuePage: QueuePageBody | ((query: URLSearchParams) => Promise<Response>) = QUEUE_PAGE,
  tagsStatus = 200,
) {
  const fetchMock = vi.fn((request: Request) => {
    const url = new URL(request.url);
    const path = url.pathname;
    if (path === QUEUE_PATH) {
      return typeof queuePage === "function" ? queuePage(url.searchParams) : json(queuePage);
    }
    if (path === "/api/v1/materials/tags") {
      if (tagsStatus !== 200) {
        return Promise.resolve(
          new Response(JSON.stringify({ detail: "Tags are down" }), {
            status: tagsStatus,
            headers: { "Content-Type": "application/json" },
          }),
        );
      }
      return json({ tags: ["sql"] });
    }
    if (path === "/api/v1/materials/authors") {
      return json({ authors: ["Knuth"] });
    }
    if (request.method === "POST" && path.endsWith("/start")) {
      if (startStatus !== 204) {
        return Promise.resolve(
          new Response(JSON.stringify({ detail: "The material is already started" }), {
            status: startStatus,
            headers: { "Content-Type": "application/json" },
          }),
        );
      }
      return Promise.resolve(new Response(null, { status: 204 }));
    }
    return Promise.reject(new Error(`unexpected request: ${path}`));
  });
  vi.stubGlobal("fetch", fetchMock);
  return fetchMock;
}

function ReturnPathProbe() {
  const location = useLocation();
  const from = (location.state as { from?: string } | null)?.from ?? "";
  return <output data-testid="from">{from}</output>;
}

function queueQueries(fetchMock: ReturnType<typeof stubFetch>): URLSearchParams[] {
  return fetchMock.mock.calls
    .map(([request]) => new URL(request.url))
    .filter((url) => url.pathname === QUEUE_PATH)
    .map((url) => url.searchParams);
}

function renderPage(search = "?order=asc") {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  return render(
    <QueryClientProvider client={client}>
      <ContextMenuProvider>
        <MemoryRouter initialEntries={[`/materials/queue${search}`]}>
          <Routes>
            <Route path="/materials/queue" element={withToaster(<ListMaterialsQueuePage />)} />
            <Route path="/materials/update" element={<ReturnPathProbe />} />
            <Route path="*" element={null} />
          </Routes>
        </MemoryRouter>
      </ContextMenuProvider>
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
  HTMLDialogElement.prototype.showModal = vi.fn();
  HTMLDialogElement.prototype.close = vi.fn();
});

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

describe("ListMaterialsQueuePage", () => {
  it("renders one start dialog for the whole list", async () => {
    stubFetch();
    renderPage();
    await screen.findByText(/Second/);

    expect(document.querySelectorAll("dialog")).toHaveLength(1);
    expect(screen.getByText("Start date")).toBeTruthy();
  });

  it("points an empty queue at the form of a new material", async () => {
    stubFetch(204, { ...QUEUE_PAGE, total_count: 0, items: [] });
    renderPage();

    const link = await screen.findByRole("link", { name: "Add a material" });

    expect(link.getAttribute("href")).toBe("/materials/add");
  });

  it("starts the material whose button was pressed", async () => {
    const fetchMock = stubFetch();
    renderPage();
    await screen.findByText(/Second/);

    fireEvent.click(screen.getAllByRole("button", { name: "Start" })[0]!);
    const confirm = document.querySelector<HTMLButtonElement>("#start-material-confirm");
    if (!confirm) {
      throw new Error("confirm button not found");
    }
    fireEvent.click(confirm);

    await waitFor(() => {
      const started = fetchMock.mock.calls
        .map(([request]) => new URL(request.url).pathname)
        .filter((path) => path.endsWith("/start"));
      expect(started).toEqual([`/api/v1/materials/${FIRST_ID}/start`]);
    });
  });

  it("reports the start and stores what it has earned", async () => {
    const fetchMock = stubFetch();
    renderPage();
    await screen.findByText(/Second/);

    fireEvent.click(screen.getAllByRole("button", { name: "Start" })[0]!);
    fireEvent.click(document.querySelector<HTMLButtonElement>("#start-material-confirm")!);

    await waitFor(() => expect(toastLines()).toEqual(["Material started."]));
    const paths = fetchMock.mock.calls.map(([request]) => new URL(request.url).pathname);
    expect(paths.filter((path) => path === AWARD_PATH)).toHaveLength(1);
  });

  it("shows a start failure inside the dialog and not in a browser alert", async () => {
    const alert = vi.fn();
    vi.stubGlobal("alert", alert);
    stubFetch(409);
    renderPage();
    await screen.findByText(/Second/);

    fireEvent.click(screen.getAllByRole("button", { name: "Start" })[0]!);
    fireEvent.click(document.querySelector<HTMLButtonElement>("#start-material-confirm")!);

    const message = await screen.findByRole("alert", { hidden: true });
    expect(message.textContent).toContain("The material is already started");
    expect(message.closest("dialog")).not.toBeNull();
    expect(alert).not.toHaveBeenCalled();
  });

  it("passes the router location as the return path of Edit", async () => {
    stubFetch();
    renderPage();
    await screen.findByText(/Second/);

    fireEvent.click(screen.getAllByRole("button", { name: "Actions" })[0]!);
    fireEvent.click(screen.getByRole("menuitem", { name: "Edit" }));

    expect((await screen.findByTestId("from")).textContent).toBe("/materials/queue?order=asc");
  });
});

const EMPTY_PAGE = { next_token: null, total_count: 0, items: [] };

describe("ListMaterialsQueuePage search", () => {
  it("sends no filter without a search", async () => {
    const fetchMock = stubFetch();
    renderPage("");
    await screen.findByText(/Second/);

    const query = queueQueries(fetchMock).at(-1);
    expect(
      ["title_query", "author", "tags_query", "material_type"].filter((k) => query?.has(k)),
    ).toEqual([]);
  });

  it("passes the filters from the URL to the API", async () => {
    const fetchMock = stubFetch();

    renderPage("?title_query=память&author=Кандель&tags_query=sql+db&material_type=book");

    await waitFor(() => expect(queueQueries(fetchMock).at(-1)?.get("title_query")).toBe("память"));
    const query = queueQueries(fetchMock).at(-1);
    expect(query?.get("author")).toBe("Кандель");
    expect(query?.get("tags_query")).toBe("sql db");
    expect(query?.get("material_type")).toBe("book");
  });

  it("drops an unknown material type of the URL", async () => {
    const fetchMock = stubFetch();

    renderPage("?material_type=podcast");

    await waitFor(() => expect(queueQueries(fetchMock)).not.toHaveLength(0));
    expect(queueQueries(fetchMock).at(-1)?.has("material_type")).toBe(false);
  });

  it("searches by the typed title", async () => {
    const fetchMock = stubFetch();
    renderPage("");

    fireEvent.change(await screen.findByLabelText("Title"), { target: { value: "rust" } });

    await waitFor(() => expect(queueQueries(fetchMock).at(-1)?.get("title_query")).toBe("rust"));
  });

  it.each(["", "?title_query=first"])(
    "shows what to expect of a material, search '%s'",
    async (search) => {
      stubFetch(204, { ...QUEUE_PAGE, total_count: 1, items: [queueItem(FIRST_ID, "First")] });
      renderPage(search);

      await screen.findByRole("heading", { name: "Forecast" });
      expect(factValues("Mean")).toEqual(["10 pages per day"]);
      expect(factValues("Duration")).toEqual(["11 days"]);
      expect(factValues("Completion")).toEqual(["2026-02-11"]);
    },
  );

  it("expects nothing of a material whose type has no mean", async () => {
    const item = {
      ...queueItem(FIRST_ID, "First"),
      expected_mean: null,
      expected_duration: null,
      expected_completion_date: null,
    };
    stubFetch(204, { ...QUEUE_PAGE, total_count: 1, items: [item] });
    renderPage("");

    await screen.findByRole("heading", { name: "Forecast" });
    expect(factValues("Mean")).toEqual(["n/a"]);
    expect(factValues("Duration")).toEqual(["n/a"]);
    expect(factValues("Completion")).toEqual(["n/a"]);
  });

  const marked = () => [...document.querySelectorAll("mark")].map((mark) => mark.textContent);

  it("marks the words of the title and the author as a whole", async () => {
    stubFetch(204, { ...QUEUE_PAGE, title_match: "words" });
    renderPage("?title_query=st+FIR&author=auth");
    await screen.findByText(/Second/);

    expect(marked()).toEqual(["First", "Auth", "Auth"]);
    expect(screen.queryByText(/showing similar titles/)).toBeNull();
  });

  it("says that the titles are only similar and marks the words alike", async () => {
    stubFetch(204, { ...QUEUE_PAGE, title_match: "similar" });
    renderPage("?title_query=secand");

    expect(await screen.findByText("No exact matches, showing similar titles")).toBeTruthy();
    expect(marked()).toEqual(["Second"]);
  });

  it("marks nothing without a search", async () => {
    stubFetch(204, { ...QUEUE_PAGE, title_match: null });
    renderPage("");
    await screen.findByText(/Second/);

    expect(marked()).toEqual([]);
  });

  it("does not promise similar titles when nothing is found", async () => {
    stubFetch(204, { ...EMPTY_PAGE, title_match: "similar" });
    renderPage("?title_query=nothing");
    await screen.findByText(/No materials found/);

    expect(screen.queryByText(/showing similar titles/)).toBeNull();
  });

  it("keeps the form when the search finds nothing", async () => {
    stubFetch(204, EMPTY_PAGE);
    renderPage("?author=Nobody");

    await screen.findByText(/No materials found/);

    expect(screen.getByLabelText<HTMLInputElement>("Author").value).toBe("Nobody");
  });

  it("shows no form over an empty queue", async () => {
    stubFetch(204, EMPTY_PAGE);
    renderPage("");

    await screen.findByText(/No materials found/);

    expect(screen.queryByLabelText("Title")).toBeNull();
  });

  it("writes the search to the URL on submit, so Edit returns to it", async () => {
    stubFetch();
    renderPage("");
    fireEvent.change(await screen.findByLabelText("Title"), { target: { value: " rust " } });
    fireEvent.change(screen.getByLabelText("Author"), { target: { value: "Knuth" } });

    fireEvent.click(screen.getByRole("button", { name: "Search" }));
    fireEvent.click(screen.getAllByRole("button", { name: "Actions" })[0]!);
    fireEvent.click(screen.getByRole("menuitem", { name: "Edit" }));

    expect((await screen.findByTestId("from")).textContent).toBe(
      "/materials/queue?title_query=rust&author=Knuth",
    );
  });

  it("keeps the form while the queue loads after the search is erased", async () => {
    let respond: (response: Promise<Response>) => void = () => {};
    const fullQueue = new Promise<Response>((resolve) => {
      respond = resolve;
    });
    const fetchMock = stubFetch(204, (query) =>
      query.has("author") ? json(EMPTY_PAGE) : fullQueue,
    );
    renderPage("?author=Nobody");
    await screen.findByText(/No materials found/);
    const author = screen.getByLabelText("Author");

    fireEvent.change(author, { target: { value: "" } });
    await waitFor(() => expect(queueQueries(fetchMock).at(-1)?.has("author")).toBe(false));

    expect(screen.getByLabelText("Author")).toBe(author);
    expect(screen.queryByRole("link", { name: "Add a material" })).toBeNull();

    respond(json(QUEUE_PAGE));
    await screen.findByText(/Second/);
    expect(screen.getByLabelText("Author")).toBe(author);
  });

  it("returns to the first page when the search changes", async () => {
    const fetchMock = stubFetch(204, { ...QUEUE_PAGE, next_token: "t" });
    renderPage("");
    await screen.findByText(/Second/);
    fireEvent.click(screen.getAllByRole("button", { name: /Next/ })[0]!);
    await waitFor(() => expect(queueQueries(fetchMock).at(-1)?.get("next_token")).toBe("t"));

    fireEvent.change(screen.getByLabelText("Title"), { target: { value: "rust" } });

    await waitFor(() => expect(queueQueries(fetchMock).at(-1)?.get("title_query")).toBe("rust"));
    const searches = queueQueries(fetchMock).filter((query) => query.has("title_query"));
    expect(searches.filter((query) => query.has("next_token"))).toEqual([]);
  });

  it("keeps the form when the search fails, so it can be corrected", async () => {
    stubFetch(204, (query) =>
      query.has("title_query") ? json({ detail: "Too long" }, 422) : json(QUEUE_PAGE),
    );
    renderPage("?title_query=long");

    await screen.findByRole("alert");
    fireEvent.change(screen.getByLabelText("Title"), { target: { value: "" } });

    await screen.findByText(/Second/);
  });

  it("drops the material type when its text is erased", async () => {
    const fetchMock = stubFetch();
    renderPage("?material_type=book");
    await screen.findByText(/Second/);
    expect(queueQueries(fetchMock).at(-1)?.get("material_type")).toBe("book");

    const materialType = screen.getByLabelText("Material type");
    fireEvent.focus(materialType);
    fireEvent.change(materialType, { target: { value: "bo" } });
    fireEvent.change(materialType, { target: { value: "" } });

    await waitFor(() => expect(queueQueries(fetchMock).at(-1)?.has("material_type")).toBe(false));
  });

  it("lists the queue when the suggestions fail to load", async () => {
    stubFetch(204, QUEUE_PAGE, 500);
    renderPage("");

    await screen.findByText(/Second/);

    expect((await screen.findByRole("alert")).textContent).toContain("Suggestions unavailable");
    expect(screen.getAllByRole("button", { name: "Start" })).toHaveLength(2);
  });
});
