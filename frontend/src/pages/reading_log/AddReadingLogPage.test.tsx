import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { Link, MemoryRouter, useLocation } from "react-router-dom";
import { afterEach, describe, expect, it, vi } from "vitest";

import type { GetOverviewResponse } from "../../api/schema";
import { overview } from "../../motivation/testData";
import { AWARD_PATH, toastLines, withToaster } from "../../test/toaster";
import { dateInputValue } from "../../utils/dateInputValue";
import { AddReadingLogPage } from "./AddReadingLogPage";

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

const READING_NOW_ID = "11111111-1111-1111-1111-111111111111";
const CHOSEN_ID = "22222222-2222-2222-2222-222222222222";
const REREAD_ID = "33333333-3333-3333-3333-333333333333";
const ADD_URL = "/reading_logs/add-view";
const COMPLETION_INFO_PATH = /^\/api\/v1\/materials\/([^/]+)\/completion-info$/;

function json(status: number, body: unknown): Promise<Response> {
  return Promise.resolve(
    new Response(JSON.stringify(body), { status, headers: { "Content-Type": "application/json" } }),
  );
}

function stubFetch(
  readingNowId: string | null,
  addStatus = 201,
  overviewBody?: GetOverviewResponse,
) {
  const fetchMock = vi.fn((request: Request) => {
    const path = new URL(request.url).pathname;
    if (path === "/api/v1/reading_logs/material-reading-now") {
      return json(200, { material_id: readingNowId });
    }
    if (path === "/api/v1/materials/reading-titles") {
      return json(200, { items: { [READING_NOW_ID]: "Reading now", [CHOSEN_ID]: "Chosen" } });
    }
    if (path === "/api/v1/materials/rereading-titles") {
      return json(200, { items: { [REREAD_ID]: "Read again" } });
    }
    if (overviewBody && path === "/api/v1/system/analytics/overview") {
      return json(200, overviewBody);
    }
    if (COMPLETION_INFO_PATH.test(path)) {
      return json(200, {
        material_pages: 100,
        material_type: "book",
        pages_read: 10,
        read_days: 1,
      });
    }
    if (request.method === "POST" && path === "/api/v1/reading_logs/") {
      return json(addStatus, { detail: "The record already exists" });
    }
    return json(404, { detail: `unexpected ${path}` });
  });
  vi.stubGlobal("fetch", fetchMock);
  return fetchMock;
}

function requestCount(fetchMock: ReturnType<typeof stubFetch>, path: string): number {
  return fetchMock.mock.calls.filter(([request]) => new URL(request.url).pathname === path).length;
}

function completionInfoMaterialIds(fetchMock: ReturnType<typeof stubFetch>): string[] {
  return fetchMock.mock.calls
    .map(([request]) => COMPLETION_INFO_PATH.exec(new URL(request.url).pathname)?.[1])
    .filter((id): id is string => id !== undefined);
}

function CurrentPath() {
  return <p data-testid="path">{useLocation().pathname}</p>;
}

function renderPage(url: string | { pathname: string; search: string; state: unknown } = ADD_URL) {
  const qc = new QueryClient({
    defaultOptions: { queries: { retry: false }, mutations: { retry: false } },
  });
  render(
    <MemoryRouter initialEntries={[url]}>
      <QueryClientProvider client={qc}>
        {withToaster(<AddReadingLogPage />)}
        <CurrentPath />
        <Link to={ADD_URL}>Add another</Link>
      </QueryClientProvider>
    </MemoryRouter>,
  );
}

async function submitLog(material = "Reading now") {
  await screen.findByDisplayValue(material);
  fireEvent.change(screen.getByPlaceholderText("Enter the date"), {
    target: { value: "2026-01-05" },
  });
  fireEvent.change(screen.getByPlaceholderText("Enter a count of items"), {
    target: { value: "10" },
  });
  fireEvent.click(screen.getByRole("button", { name: "Add" }));
}

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

describe("AddReadingLogPage material selection", () => {
  it("selects the material being read now", async () => {
    const fetchMock = stubFetch(READING_NOW_ID);
    renderPage();

    await waitFor(() => {
      expect(completionInfoMaterialIds(fetchMock)).toEqual([READING_NOW_ID]);
    });
  });

  it("goes to the material being read when the address names no material any more", async () => {
    stubFetch(READING_NOW_ID);
    renderPage(`${ADD_URL}?material_id=${CHOSEN_ID}`);
    const input = await screen.findByDisplayValue("Chosen");
    fireEvent.focus(input);
    fireEvent.change(input, { target: { value: "again" } });
    fireEvent.click(screen.getByRole("option", { name: "Read again (reread)" }));
    expect(await screen.findByDisplayValue("Read again (reread)")).toBeTruthy();

    fireEvent.click(screen.getByRole("link", { name: "Add another" }));

    expect(await screen.findByDisplayValue("Reading now")).toBeTruthy();
  });

  it("starts with the date of today", async () => {
    stubFetch(READING_NOW_ID);
    renderPage();

    const date = await screen.findByLabelText<HTMLInputElement>("Date");
    expect(date.value).toBe(dateInputValue());
  });

  it("leaves the material empty when none is being read", async () => {
    const fetchMock = stubFetch(null);
    renderPage();

    expect(await screen.findByText("Add reading log")).not.toBeNull();
    expect(screen.queryByText(/Failed to load/)).toBeNull();
    expect(completionInfoMaterialIds(fetchMock)).toEqual([]);
  });

  it("prefers the material chosen in the URL", async () => {
    const fetchMock = stubFetch(READING_NOW_ID);
    renderPage(`/reading_logs/add-view?material_id=${CHOSEN_ID}`);

    expect(await screen.findByText("Add reading log")).not.toBeNull();
    expect(completionInfoMaterialIds(fetchMock)).toEqual([CHOSEN_ID]);
  });

  it("offers the materials being reread and says so", async () => {
    stubFetch(READING_NOW_ID);
    renderPage();
    const input = await screen.findByDisplayValue("Reading now");

    fireEvent.focus(input);
    fireEvent.change(input, { target: { value: "" } });

    const options = screen.getAllByRole("option").map((option) => option.textContent);
    expect(options).toEqual(["Chosen", "Read again (reread)", "Reading now"]);
    expect(screen.getByText(/10 of 100/).textContent).not.toContain("Reread");
  });

  it("tells that the progress is of the reread", async () => {
    const fetchMock = stubFetch(null);
    renderPage(`/reading_logs/add-view?material_id=${REREAD_ID}`);

    expect(await screen.findByDisplayValue("Read again (reread)")).toBeTruthy();
    expect(screen.getByText(/10 of 100/).textContent).toContain("Reread: 10 of 100, 10%");
    expect(completionInfoMaterialIds(fetchMock)).toEqual([REREAD_ID]);
  });

  it("reloads what depends on the reading progress once a log is added", async () => {
    const fetchMock = stubFetch(READING_NOW_ID);
    renderPage();
    await submitLog();

    await waitFor(() => {
      expect(requestCount(fetchMock, "/api/v1/materials/reading-titles")).toBe(2);
      expect(requestCount(fetchMock, "/api/v1/materials/rereading-titles")).toBe(2);
      expect(requestCount(fetchMock, "/api/v1/reading_logs/material-reading-now")).toBe(2);
    });
  });

  it("shows the way left to the goal of the day", async () => {
    stubFetch(READING_NOW_ID, 201, overview({ pages_today: 10 }));
    renderPage();

    expect(await screen.findByText("30 pages to today's goal of 40.")).toBeTruthy();
  });

  it("reports the log and stores what it has earned", async () => {
    const fetchMock = stubFetch(READING_NOW_ID);
    renderPage();
    await submitLog();

    await waitFor(() => expect(requestCount(fetchMock, AWARD_PATH)).toBe(1));
    expect(toastLines()).toEqual(["Reading logged."]);
  });

  it("celebrates nothing when the log is refused", async () => {
    const fetchMock = stubFetch(READING_NOW_ID, 409);
    renderPage();
    await submitLog();

    expect(await screen.findByText("The record already exists")).toBeTruthy();
    expect(toastLines()).toEqual([]);
    expect(requestCount(fetchMock, AWARD_PATH)).toBe(0);
  });

  it("returns to the materials being read when the page was opened on its own", async () => {
    stubFetch(READING_NOW_ID);
    renderPage();
    await submitLog();

    await waitFor(() => {
      expect(screen.getByTestId("path").textContent).toBe("/materials/reading");
    });
  });

  it("returns to the rereads when the log is of a material being reread", async () => {
    stubFetch(READING_NOW_ID);
    renderPage(`${ADD_URL}?material_id=${REREAD_ID}`);
    await submitLog("Read again (reread)");

    await waitFor(() => {
      expect(screen.getByTestId("path").textContent).toBe("/materials/rereading");
    });
  });

  it("returns to the page the form was opened from, a reread or not", async () => {
    stubFetch(READING_NOW_ID);
    renderPage({
      pathname: ADD_URL,
      search: `?material_id=${REREAD_ID}`,
      state: { from: "/materials/completed" },
    });
    await submitLog("Read again (reread)");

    await waitFor(() => {
      expect(screen.getByTestId("path").textContent).toBe("/materials/completed");
    });
  });
});
