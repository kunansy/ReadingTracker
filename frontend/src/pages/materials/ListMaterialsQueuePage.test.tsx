// @vitest-environment jsdom
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { MemoryRouter, Route, Routes, useLocation } from "react-router-dom";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { ContextMenuProvider } from "../../contexts/ContextMenuContext";
import { AWARD_PATH, toastLines, withToaster } from "../../test/toaster";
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

function estimate(materialId: string, title: string) {
  return {
    material: {
      material_id: materialId,
      title,
      authors: "Author",
      pages: 100,
      material_type: "book",
      tags: [],
      link: null,
      added_at: "2026-01-01T00:00:00",
      is_outlined: false,
    },
    will_be_started: "2026-02-01",
    will_be_completed: "2026-02-11",
    expected_duration: 10,
  };
}

const QUEUE_PAGE = {
  next_token: null,
  total_count: 2,
  mean: { book: 10 },
  estimates: [estimate(FIRST_ID, "First"), estimate(SECOND_ID, "Second")],
};

function stubFetch(startStatus = 204, queuePage: object = QUEUE_PAGE) {
  const fetchMock = vi.fn((request: Request) => {
    const path = new URL(request.url).pathname;
    if (path === "/api/v1/materials/queue") {
      return Promise.resolve(
        new Response(JSON.stringify(queuePage), {
          status: 200,
          headers: { "Content-Type": "application/json" },
        }),
      );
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

function renderPage() {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  return render(
    <QueryClientProvider client={client}>
      <ContextMenuProvider>
        <MemoryRouter initialEntries={["/materials/queue?order=asc"]}>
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
    stubFetch(204, { ...QUEUE_PAGE, total_count: 0, estimates: [] });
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
