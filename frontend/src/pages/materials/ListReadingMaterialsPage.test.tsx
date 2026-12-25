// @vitest-environment jsdom
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { act, cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { ContextMenuProvider } from "../../contexts/ContextMenuContext";
import { achievements, overview } from "../../motivation/testData";
import { AWARD_PATH, toastLines, withToaster } from "../../test/toaster";
import { factValues } from "../../test/facts";
import { ListReadingMaterialsPage } from "./ListReadingMaterialsPage";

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

const MATERIAL_ID = "5c8a1f8e-3f2b-4c9a-9d6e-1a2b3c4d5e6f";
const OTHER_ID = "6d9b2f9f-4a3c-4d0b-8e7f-2b3c4d5e6f70";
const COMPLETE_PATH = completePath(MATERIAL_ID);
const LIST_PATH = "/api/v1/materials/reading";
const PROGRESS_PATH = `${LIST_PATH}/progress`;

function completePath(materialId: string): string {
  return `/api/v1/materials/${materialId}/complete`;
}

function analyticsPath(materialId: string): string {
  return `/api/v1/materials/${materialId}/analytics`;
}

const MATERIAL = {
  material_id: MATERIAL_ID,
  title: "War and Peace",
  authors: "Tolstoy",
  pages: 1300,
  material_type: "book",
  tags: [],
  link: null,
  added_at: "2026-01-01T00:00:00",
  is_outlined: false,
  started_at: "2026-01-02T00:00:00Z",
  completed_at: null,
  sort_key: "2026-01-01T00:00:00.000000$$1",
};
const READING_ITEMS = [
  MATERIAL,
  {
    ...MATERIAL,
    material_id: OTHER_ID,
    title: "Dead Souls",
    started_at: "2026-01-03T00:00:00Z",
  },
];

const PROGRESS = {
  items: [
    { material_id: OTHER_ID, percent_completed: 20, remaining_pages: 800, remaining_days: null },
    { material_id: MATERIAL_ID, percent_completed: 90, remaining_pages: 130, remaining_days: 1 },
  ],
};

const STATISTICS = {
  material: MATERIAL,
  started_at: "2026-01-02",
  duration: 10,
  lost_time: 4,
  total: 1170,
  total_reading_duration: "10 days",
  percent_completed: 90,
  remaining_pages: 130,
  remaining_days: 1,
  would_be_completed: "2026-01-12",
  completed_at: null,
  notes_count: 0,
  mean: 130,
  rereads_count: 0,
};

type Reply = (request: Request) => Promise<Response>;

const never: Reply = () => new Promise(() => undefined);
const failing: Reply = () =>
  Promise.resolve(
    new Response(JSON.stringify({ detail: "broken" }), {
      status: 500,
      headers: { "Content-Type": "application/json" },
    }),
  );

function json(body: unknown): Response {
  return new Response(JSON.stringify(body), {
    status: 200,
    headers: { "Content-Type": "application/json" },
  });
}

interface Replies {
  items?: typeof READING_ITEMS;
  list?: Reply;
  progress?: Reply;
  analytics?: Reply;
  otherAnalytics?: Reply;
}

function stubFetch({
  items = READING_ITEMS,
  list = () => Promise.resolve(json({ items, next_token: null, total_count: items.length })),
  progress = () => Promise.resolve(json(PROGRESS)),
  analytics = () => Promise.resolve(json({ statistics: STATISTICS })),
  otherAnalytics = analytics,
}: Replies = {}) {
  const replies: Record<string, Reply> = {
    [LIST_PATH]: list,
    [PROGRESS_PATH]: progress,
    [analyticsPath(MATERIAL_ID)]: analytics,
    [analyticsPath(OTHER_ID)]: otherAnalytics,
    "/api/v1/system/analytics/overview": () => Promise.resolve(json(overview())),
    [AWARD_PATH]: () => Promise.resolve(json(achievements())),
    [COMPLETE_PATH]: () => Promise.resolve(new Response(null, { status: 204 })),
    [completePath(OTHER_ID)]: () => Promise.resolve(new Response(null, { status: 204 })),
  };
  const fetchMock = vi.fn((request: Request) => {
    const path = new URL(request.url).pathname;
    return replies[path]?.(request) ?? Promise.reject(new Error(`unexpected request: ${path}`));
  });
  vi.stubGlobal("fetch", fetchMock);
  return fetchMock;
}

function requestsTo(fetchMock: ReturnType<typeof stubFetch>, path: string): number {
  return fetchMock.mock.calls.filter(([request]) => new URL(request.url).pathname === path).length;
}

function card(materialId: string): HTMLElement {
  const element = document.getElementById(materialId);
  if (!element) {
    throw new Error(`no card of ${materialId}`);
  }
  return element;
}

function openAnalytics(materialId: string): void {
  fireEvent.click(within(card(materialId)).getByRole("button", { name: "Analytics" }));
}

async function completeBodies(fetchMock: ReturnType<typeof stubFetch>): Promise<unknown[]> {
  const requests = fetchMock.mock.calls
    .map(([request]) => request)
    .filter((request) => new URL(request.url).pathname === COMPLETE_PATH);
  return Promise.all(requests.map((request) => request.clone().json()));
}

function renderPage() {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  return render(
    <QueryClientProvider client={client}>
      <ContextMenuProvider>
        <MemoryRouter initialEntries={["/materials/reading"]}>
          {withToaster(<ListReadingMaterialsPage />)}
        </MemoryRouter>
      </ContextMenuProvider>
    </QueryClientProvider>,
  );
}

const showModal = vi.fn();

class NoopResizeObserver {
  observe() {}
  unobserve() {}
  disconnect() {}
}

beforeEach(() => {
  vi.stubGlobal("ResizeObserver", NoopResizeObserver);
  showModal.mockClear();
  HTMLDialogElement.prototype.showModal = showModal;
  HTMLDialogElement.prototype.close = vi.fn();
});

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
  vi.unstubAllEnvs();
});

async function openDialog(materialId = MATERIAL_ID) {
  await screen.findByText(/War and Peace/);
  fireEvent.click(within(card(materialId)).getByRole("button", { name: "Complete" }));
}

function confirm() {
  clickButton("#complete-material-confirm");
}

function clickButton(selector: string) {
  const button = document.querySelector<HTMLButtonElement>(selector);
  if (!button) {
    throw new Error(`button not found: ${selector}`);
  }
  fireEvent.click(button);
}

describe("ListReadingMaterialsPage", () => {
  it("points an empty list at the queue", async () => {
    stubFetch({ items: [] });
    renderPage();

    const link = await screen.findByRole("link", { name: "Pick the next one from the queue" });

    expect(link.getAttribute("href")).toBe("/materials/queue");
  });

  it("keeps the way back from a page that became empty", async () => {
    stubFetch({
      list: (request) =>
        Promise.resolve(
          new URL(request.url).searchParams.get("next_token") === "page-2"
            ? json({ items: [], next_token: null, total_count: 2 })
            : json({ items: READING_ITEMS, next_token: "page-2", total_count: 2 }),
        ),
    });
    renderPage();
    await screen.findByText(/War and Peace/);

    fireEvent.click(screen.getAllByRole("button", { name: "Next »" })[0]!);

    expect(await screen.findByText("No reading materials found")).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: "« Prev" }));
    expect(await screen.findByText(/War and Peace/)).toBeTruthy();
  });
});

describe("ListReadingMaterialsPage list", () => {
  it("shows the day every material was started", async () => {
    stubFetch();
    renderPage();

    await screen.findAllByText("Started");

    expect(factValues("Started")).toEqual(["2026-01-02", "2026-01-03"]);
  });

  it("shows the same day west of UTC", async () => {
    vi.stubEnv("TZ", "America/New_York");
    stubFetch();
    renderPage();

    await screen.findAllByText("Started");

    expect(factValues("Started")).toEqual(["2026-01-02", "2026-01-03"]);
  });
});

describe("ListReadingMaterialsPage progress", () => {
  it("shows how far the end of every material is", async () => {
    stubFetch();
    renderPage();

    expect(await screen.findByText("130 pages left: one sitting at your pace.")).toBeTruthy();
    expect(screen.getByText("800 pages left.")).toBeTruthy();
    const bar = screen.getByRole("progressbar", { name: "Read: War and Peace" });
    expect(bar.getAttribute("aria-valuenow")).toBe("90");
    expect(bar.getAttribute("aria-valuetext")).toBe("90% read");
  });

  it("shows a working list while the progress is on its way", async () => {
    let arrive: (response: Response) => void = () => undefined;
    stubFetch({
      progress: () =>
        new Promise((resolve) => {
          arrive = resolve;
        }),
    });
    renderPage();

    await openDialog();

    expect(showModal).toHaveBeenCalledTimes(1);
    expect(screen.getByText(/Dead Souls/)).toBeTruthy();
    expect(screen.queryByText("Loading…")).toBeNull();
    expect(screen.queryByRole("progressbar")).toBeNull();

    arrive(json(PROGRESS));

    expect(await screen.findAllByRole("progressbar")).toHaveLength(2);
  });

  it("asks for the progress without waiting for the list", async () => {
    const fetchMock = stubFetch({ list: never });
    renderPage();

    await waitFor(() => expect(requestsTo(fetchMock, PROGRESS_PATH)).toBe(1));
    expect(screen.getByText("Loading…")).toBeTruthy();
  });

  it("keeps the list when the progress fails", async () => {
    stubFetch({ progress: failing });
    renderPage();

    const alert = await screen.findByRole("alert");

    expect(alert.textContent).toContain("Could not load the progress");
    expect(screen.getByText(/War and Peace/)).toBeTruthy();
    expect(screen.queryByRole("progressbar")).toBeNull();
  });
});

describe("ListReadingMaterialsPage analytics", () => {
  it("tells the toggles of the cards apart by their titles", async () => {
    stubFetch();
    renderPage();
    await screen.findByText(/War and Peace/);

    const descriptions = [MATERIAL_ID, OTHER_ID].map((materialId) => {
      const toggle = within(card(materialId)).getByRole("button", { name: "Analytics" });
      const titleId = toggle.getAttribute("aria-describedby") ?? "";
      return document.getElementById(titleId)?.textContent;
    });

    expect(descriptions).toEqual(["War and Peace", "Dead Souls"]);
    expect(screen.queryByRole("region")).toBeNull();
  });

  it("asks for the analytics of the opened material only", async () => {
    const fetchMock = stubFetch();
    renderPage();
    await screen.findByText(/War and Peace/);
    expect(requestsTo(fetchMock, analyticsPath(MATERIAL_ID))).toBe(0);

    openAnalytics(MATERIAL_ID);

    await screen.findByText("Would be completed");
    expect(factValues("Would be completed")).toEqual(["2026-01-12"]);
    expect(factValues("Lost time")).toEqual(["4 days"]);
    expect(requestsTo(fetchMock, analyticsPath(MATERIAL_ID))).toBe(1);
    expect(requestsTo(fetchMock, analyticsPath(OTHER_ID))).toBe(0);
  });

  it("does not speak of a material being read as of a completed one", async () => {
    const statistics = { ...STATISTICS, notes_count: 3 };
    stubFetch({ analytics: () => Promise.resolve(json({ statistics })) });
    renderPage();
    await screen.findByText(/War and Peace/);

    openAnalytics(MATERIAL_ID);

    await screen.findByText("Is being read");
    expect(factValues("Is being read")).toEqual(["10 days"]);
    expect(screen.queryByText("Was being read")).toBeNull();
    expect(screen.queryByText(/the outline is one step away/)).toBeNull();
  });

  it("shows that nothing remains of a material read to the end", async () => {
    const statistics = { ...STATISTICS, remaining_pages: 0, remaining_days: 0 };
    stubFetch({ analytics: () => Promise.resolve(json({ statistics })) });
    renderPage();
    await screen.findByText(/War and Peace/);

    openAnalytics(MATERIAL_ID);

    await screen.findByRole("heading", { name: "Remains" });
    expect(factValues("Pages left")).toEqual(["0"]);
    expect(factValues("Days left")).toEqual(["0"]);
  });

  it("says when the end is unknown", async () => {
    const statistics = { ...STATISTICS, remaining_days: null, would_be_completed: null };
    stubFetch({ analytics: () => Promise.resolve(json({ statistics })) });
    renderPage();
    await screen.findByText(/War and Peace/);

    openAnalytics(MATERIAL_ID);

    await screen.findByText("Days left");
    expect(factValues("Days left")).toEqual(["n/a"]);
    expect(factValues("Would be completed")).toEqual(["n/a"]);
  });

  it("shows that the analytics are loading", async () => {
    stubFetch({ analytics: never });
    renderPage();
    await screen.findByText(/War and Peace/);

    openAnalytics(MATERIAL_ID);

    expect(await screen.findByText("Loading the analytics…")).toBeTruthy();
  });

  it("keeps the list when the analytics fail", async () => {
    stubFetch({ analytics: failing });
    renderPage();
    await screen.findByText(/War and Peace/);

    openAnalytics(MATERIAL_ID);

    expect(await screen.findByText(/Could not load the analytics/)).toBeTruthy();
    expect(screen.getByText(/Dead Souls/)).toBeTruthy();
  });
});

describe("ListReadingMaterialsPage complete dialog", () => {
  it("completes without an outline by default", async () => {
    const fetchMock = stubFetch();
    renderPage();

    await openDialog();
    confirm();

    await waitFor(async () => {
      const bodies = await completeBodies(fetchMock);
      expect(bodies).toHaveLength(1);
      expect(bodies[0]).toMatchObject({ is_outlined: false });
    });
  });

  it("sends the outline flag when the checkbox is ticked", async () => {
    const fetchMock = stubFetch();
    renderPage();

    await openDialog();
    fireEvent.click(screen.getByLabelText("With outline"));
    confirm();

    await waitFor(async () => {
      const bodies = await completeBodies(fetchMock);
      expect(bodies).toHaveLength(1);
      expect(bodies[0]).toMatchObject({ is_outlined: true });
    });
  });

  it.each([
    { notesCount: 3, isOutlined: false, detail: ["Its notes are one step away from an outline."] },
    { notesCount: 3, isOutlined: true, detail: [] },
    { notesCount: 0, isOutlined: false, detail: [] },
  ])(
    "reports the end of a material with $notesCount notes, outlined: $isOutlined",
    async ({ notesCount, isOutlined, detail }) => {
      const statistics = { ...STATISTICS, notes_count: notesCount };
      const fetchMock = stubFetch({ analytics: () => Promise.resolve(json({ statistics })) });
      renderPage();

      await openDialog();
      openAnalytics(MATERIAL_ID);
      await waitFor(() => {
        expect(factValues("Notes")).toEqual([String(notesCount)]);
      });
      if (isOutlined) {
        fireEvent.click(screen.getByLabelText("With outline"));
      }
      confirm();

      await waitFor(() => expect(toastLines()).toEqual(["Material completed.", ...detail]));
      const paths = fetchMock.mock.calls.map(([request]) => new URL(request.url).pathname);
      expect(paths.filter((path) => path === AWARD_PATH)).toHaveLength(1);
    },
  );

  it("counts the notes of a material whose analytics are closed", async () => {
    const statistics = { ...STATISTICS, notes_count: 3 };
    let hasAnswered = false;
    stubFetch({
      analytics: () => {
        hasAnswered = true;
        return Promise.resolve(json({ statistics }));
      },
    });
    renderPage();

    await openDialog();
    await waitFor(() => expect(hasAnswered).toBe(true));
    // React Query notifies its observers on the next macrotask
    await act(() => new Promise((resolve) => setTimeout(resolve, 0)));
    confirm();

    await waitFor(() =>
      expect(toastLines()).toEqual([
        "Material completed.",
        "Its notes are one step away from an outline.",
      ]),
    );
  });

  it("completes the chosen material and counts its own notes", async () => {
    const statistics = { ...STATISTICS, notes_count: 3 };
    const fetchMock = stubFetch({
      otherAnalytics: () => Promise.resolve(json({ statistics })),
    });
    renderPage();

    await openDialog(OTHER_ID);
    openAnalytics(OTHER_ID);
    await waitFor(() => expect(factValues("Notes")).toEqual(["3"]));
    confirm();

    await waitFor(() =>
      expect(toastLines()).toEqual([
        "Material completed.",
        "Its notes are one step away from an outline.",
      ]),
    );
    expect(requestsTo(fetchMock, completePath(OTHER_ID))).toBe(1);
    expect(requestsTo(fetchMock, COMPLETE_PATH)).toBe(0);
  });

  it.each([
    { name: "hang", analytics: never },
    { name: "fail", analytics: failing },
  ])("completes when the analytics $name", async ({ analytics }) => {
    stubFetch({ analytics });
    renderPage();

    await openDialog();
    confirm();

    await waitFor(() => expect(toastLines()).toEqual(["Material completed."]));
  });
});
