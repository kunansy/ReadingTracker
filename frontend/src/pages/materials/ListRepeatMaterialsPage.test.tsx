// @vitest-environment jsdom
import { act, cleanup, fireEvent, screen, waitFor } from "@testing-library/react";
import { Route, Routes } from "react-router-dom";
import { afterEach, describe, expect, it, vi } from "vitest";

import type { ListRepeatingQueueResponse, RepeatingQueueItem } from "../../api/schema";
import { ContextMenuProvider } from "../../contexts/ContextMenuContext";
import { overview } from "../../motivation/testData";
import { factValues } from "../../test/facts";
import { renderAt, requestsTo, stubApi, type Reply } from "../../test/api";
import { AWARD_PATH, toastLines, withToaster } from "../../test/toaster";
import { ListRepeatMaterialsPage } from "./ListRepeatMaterialsPage";

vi.mock("../../api/client", async (importOriginal) => {
  const { withAbsoluteApi } = await import("../../test/apiClient");
  return withAbsoluteApi(importOriginal<typeof import("../../api/client")>);
});

const MATERIAL_ID = "11111111-1111-4111-8111-111111111111";
const QUEUE_PATH = "/api/v1/materials/repeat";
const OVERVIEW_PATH = "/api/v1/system/analytics/overview";
const REPEAT = `POST /api/v1/materials/${MATERIAL_ID}/repeat`;

function item(fields: Partial<RepeatingQueueItem> = {}): RepeatingQueueItem {
  return {
    material_id: MATERIAL_ID,
    title: "War and Peace",
    pages: 1200,
    material_type: "book",
    is_outlined: true,
    notes_count: 12,
    cards_count: 3,
    repeats_count: 2,
    completed_at: "2026-01-10T12:00:00Z",
    last_repeated_at: "2026-03-05T12:00:00Z",
    priority_days: 45,
    priority_months: 1.5,
    ...fields,
  };
}

function queue(items: RepeatingQueueItem[] = [item()]): ListRepeatingQueueResponse {
  return { repeating_queue: items, total_count: items.length, next_token: null };
}

function renderPage(routes: Parameters<typeof stubApi>[0], url = "/materials/repeat") {
  const fetchMock = stubApi(routes);
  renderAt(
    <ContextMenuProvider>
      <Routes>
        <Route path="/materials/repeat" element={withToaster(<ListRepeatMaterialsPage />)} />
        <Route path="/notes" element={<p>Notes page</p>} />
      </Routes>
    </ContextMenuProvider>,
    url,
  );
  return fetchMock;
}

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
  vi.unstubAllEnvs();
});

describe("ListRepeatMaterialsPage", () => {
  it("shows what is known about a material to repeat", async () => {
    renderPage({ [QUEUE_PATH]: { body: queue() } });

    expect(await screen.findByRole("link", { name: "War and Peace" })).toBeTruthy();
    expect(screen.getByText("1 / 1")).toBeTruthy();
    expect(screen.getByText("Outlined")).toBeTruthy();
    expect(factValues("Completed")).toEqual(["2026-01-10"]);
    expect(factValues("Last repeated")).toEqual(["2026-03-05"]);
    expect(factValues("Notes")).toEqual(["12"]);
    expect(factValues("Priority")).toEqual(["1.5"]);
  });

  it("shows the same completion day west of UTC", async () => {
    vi.stubEnv("TZ", "America/New_York");
    const completed = item({ completed_at: "2026-01-10T00:00:00Z" });
    renderPage({ [QUEUE_PATH]: { body: queue([completed]) } });

    await screen.findByText("Completed");

    expect(factValues("Completed")).toEqual(["2026-01-10"]);
  });

  it("says a material was never repeated", async () => {
    renderPage({ [QUEUE_PATH]: { body: queue([item({ last_repeated_at: null })]) } });

    await screen.findByText("Last repeated");

    expect(factValues("Last repeated")).toEqual(["No"]);
  });

  it("links the title to the notes of the material", async () => {
    renderPage({ [QUEUE_PATH]: { body: queue() } });

    const title = await screen.findByRole("link", { name: "War and Peace" });

    expect(title.getAttribute("href")).toBe(`/notes?material_id=${MATERIAL_ID}`);
  });

  it("opens the notes on a click on the card, but not on its button", async () => {
    renderPage({ [QUEUE_PATH]: { body: queue() }, [REPEAT]: { status: 204 } });
    await screen.findByText("Outlined");

    fireEvent.click(screen.getByRole("button", { name: "Repeat" }));
    expect(screen.queryByText("Notes page")).toBeNull();

    fireEvent.click(screen.getByText("Outlined"));
    expect(await screen.findByText("Notes page")).toBeTruthy();
  });

  it("marks the material as repeated and reloads the queue", async () => {
    const fetchMock = renderPage({ [QUEUE_PATH]: { body: queue() }, [REPEAT]: { status: 204 } });
    await screen.findByText("Outlined");

    fireEvent.submit(screen.getByTitle("Repeat the material"));

    await waitFor(() => {
      expect(requestsTo(fetchMock, QUEUE_PATH)).toHaveLength(2);
    });
    expect(requestsTo(fetchMock, `/api/v1/materials/${MATERIAL_ID}/repeat`)).toHaveLength(1);
  });

  it("reports the repeat and stores what it has earned", async () => {
    const fetchMock = renderPage({ [QUEUE_PATH]: { body: queue() }, [REPEAT]: { status: 204 } });
    await screen.findByText("Outlined");

    fireEvent.submit(screen.getByTitle("Repeat the material"));

    await waitFor(() => {
      expect(requestsTo(fetchMock, AWARD_PATH)).toHaveLength(1);
    });
    expect(toastLines()).toEqual(["Repeat counted."]);
  });

  it("says how many materials have waited over a month", async () => {
    renderPage({
      [QUEUE_PATH]: { body: queue() },
      [OVERVIEW_PATH]: { body: overview({ repeat_due: 3 }) },
    });

    expect(
      await screen.findByText("3 materials have waited over a month. Start with the first one."),
    ).toBeTruthy();
  });

  it("says nothing about waiting materials over an empty list", async () => {
    const fetchMock = renderPage({
      [QUEUE_PATH]: { body: queue([]) },
      [OVERVIEW_PATH]: { body: overview({ repeat_due: 3 }) },
    });
    await screen.findByText("No repeating queue found");
    await waitFor(() => expect(requestsTo(fetchMock, OVERVIEW_PATH)).toHaveLength(1));
    // The answer has to reach the page before its absence means anything.
    await act(() => new Promise((resolve) => setTimeout(resolve, 0)));

    expect(screen.queryByText(/have waited over a month/)).toBeNull();
  });

  it("does not take a second repeat while the first one is being saved", async () => {
    renderPage({
      [QUEUE_PATH]: { body: queue() },
      [REPEAT]: () => new Promise<Reply>(() => undefined),
    });
    const button = await screen.findByRole<HTMLButtonElement>("button", { name: "Repeat" });
    expect(button.disabled).toBe(false);

    fireEvent.click(button);

    await waitFor(() => expect(button.disabled).toBe(true));
  });

  it("points an empty queue at the reading list", async () => {
    renderPage({ [QUEUE_PATH]: { body: queue([]) } });

    const link = await screen.findByRole("link", { name: "Nothing to repeat: read something new" });

    expect(link.getAttribute("href")).toBe("/materials/reading");
  });

  it("shows why the repeat failed on the card", async () => {
    renderPage({
      [QUEUE_PATH]: { body: queue() },
      [REPEAT]: { status: 409, body: { detail: "Already repeated today" } },
    });
    await screen.findByText("Outlined");

    fireEvent.submit(screen.getByTitle("Repeat the material"));

    expect((await screen.findByRole("alert")).textContent).toBe(
      "Repeat failed: Already repeated today",
    );
  });

  it("asks for outlined materials only when the URL says so", async () => {
    const fetchMock = renderPage(
      { [QUEUE_PATH]: { body: queue() } },
      "/materials/repeat?only_outlined=on",
    );
    await screen.findByText("Outlined");

    expect(requestsTo(fetchMock, QUEUE_PATH)[0]?.searchParams.get("only_outlined")).toBe("true");
    expect(screen.getByLabelText<HTMLInputElement>("Only outlined").checked).toBe(true);
  });

  it("applies the filter from the form", async () => {
    const fetchMock = renderPage({ [QUEUE_PATH]: { body: queue() } });
    await screen.findByText("Outlined");

    fireEvent.click(screen.getByLabelText("Only outlined"));
    fireEvent.click(screen.getByRole("button", { name: "Search" }));

    await waitFor(() => {
      expect(
        requestsTo(fetchMock, QUEUE_PATH).map((url) => url.searchParams.get("only_outlined")),
      ).toEqual([null, "true"]);
    });
  });

  it("says so when the queue is empty", async () => {
    renderPage({ [QUEUE_PATH]: { body: queue([]) } });

    expect(await screen.findByText("No repeating queue found")).toBeTruthy();
  });

  it("shows why the queue did not load", async () => {
    renderPage({ [QUEUE_PATH]: { status: 500, body: { detail: "Database error" } } });

    expect((await screen.findByRole("alert")).textContent).toBe("Database error");
  });
});
