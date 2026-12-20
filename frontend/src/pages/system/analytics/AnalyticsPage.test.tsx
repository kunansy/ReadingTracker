// @vitest-environment jsdom
import { cleanup, fireEvent, screen, waitFor } from "@testing-library/react";
import { afterEach, describe, expect, test, vi } from "vitest";

import { renderAt, requestsTo, stubApi } from "../../../test/api";
import { AnalyticsPage } from "./AnalyticsPage";
import { ANALYTICS, OVERVIEW, span, TODAY, trend } from "../../../test/analytics";

vi.mock("../../../api/client", async (importOriginal) => {
  const { withAbsoluteApi } = await import("../../../test/apiClient");
  return withAbsoluteApi(importOriginal<typeof import("../../../api/client")>);
});

const TREND = `${ANALYTICS}/trend`;
const TOTAL_READ = `${ANALYTICS}/total-read`;

function lastDays(request: Request): number {
  return Number(new URL(request.url).searchParams.get("last_days"));
}

function openPage(url = "/system") {
  const fetchMock = stubApi({
    [`${ANALYTICS}/overview`]: { body: OVERVIEW },
    [TREND]: (request) => ({ body: trend(lastDays(request)) }),
    [TOTAL_READ]: (request) => {
      const dates = span(lastDays(request));
      return { body: { dates, series: { book: dates.map((_, index) => 100 + index) } } };
    },
    [`${ANALYTICS}/activity-calendar`]: { body: { start: TODAY, stop: TODAY, days: [] } },
    [`${ANALYTICS}/knowledge-growth`]: { body: { dates: [], notes: [], links: [], cards: [] } },
    [`${ANALYTICS}/note-density`]: { body: { months: [], by_type: [] } },
    [`${ANALYTICS}/outline-candidates`]: { body: { items: [] } },
    [`${ANALYTICS}/outline-share`]: { body: { items: [] } },
    "/api/v1/reading_logs/material-reading-now": { body: { material_id: null } },
    "/api/v1/materials/read-titles": { body: { items: {} } },
  });
  renderAt(<AnalyticsPage />, url);
  return fetchMock;
}

function chartRequests(fetchMock: ReturnType<typeof stubApi>): string[] {
  return fetchMock.mock.calls
    .map(([request]) => new URL(request.url).pathname)
    .filter((path) => path.startsWith(`${ANALYTICS}/`) && path !== `${ANALYTICS}/overview`)
    .map((path) => path.replace(`${ANALYTICS}/`, ""));
}

function pressed(groupName: string): string | null {
  const group = screen.getByRole("group", { name: groupName });
  return group.querySelector('[aria-pressed="true"]')?.textContent ?? null;
}

function title(): string | null {
  return screen.getByRole("heading", { level: 3 }).textContent;
}

describe("AnalyticsPage", () => {
  afterEach(() => {
    cleanup();
    vi.unstubAllGlobals();
  });

  test("asks for the overview, the chart on screen and the ones next to it", async () => {
    const fetchMock = openPage();

    await screen.findByText("150 pages in the last 30 days, on 15 days of them.");

    expect(chartRequests(fetchMock)).toEqual(["trend", "total-read", "activity-calendar"]);
    expect(requestsTo(fetchMock, TOTAL_READ)[0]?.searchParams.get("last_days")).toBe("30");
    expect(requestsTo(fetchMock, `${ANALYTICS}/overview`)).toHaveLength(1);
    const [request] = requestsTo(fetchMock, TREND);
    expect(request?.searchParams.get("kind")).toBe("reading");
    expect(request?.searchParams.get("last_days")).toBe("30");
    expect(title()).toBe("Pages per day");
    expect(pressed("Charts about")).toBe("Reading");
    expect(pressed("Period")).toBe("Month");
  });

  test("the next chart is already there when it is flipped to", async () => {
    const fetchMock = openPage();
    await screen.findByText(/150 pages in the last 30 days/);
    await waitFor(() => expect(requestsTo(fetchMock, TOTAL_READ)).toHaveLength(1));

    fireEvent.click(screen.getByRole("button", { name: "Next chart" }));

    await screen.findByText("Books grew the most: +29 pages in 30 days.");
    expect(requestsTo(fetchMock, TOTAL_READ)).toHaveLength(1);
    expect(title()).toBe("Total read by type");
  });

  test("a chart seen before comes from the cache", async () => {
    const fetchMock = openPage();
    await screen.findByText(/150 pages in the last 30 days/);

    fireEvent.click(screen.getByRole("button", { name: "Next chart" }));
    await screen.findByText(/Books grew the most/);
    fireEvent.click(screen.getByRole("button", { name: "Previous chart" }));
    await screen.findByText(/150 pages in the last 30 days/);

    expect(chartRequests(fetchMock)).toEqual(["trend", "total-read", "activity-calendar"]);
  });

  test("a chart whose request waits for a material is not asked for ahead", async () => {
    const fetchMock = openPage("/system?chart=total-read");

    await screen.findByText(/Books grew the most/);

    expect(chartRequests(fetchMock)).toEqual(["total-read", "trend"]);
  });

  test("opens the chart named in the address, with its group", async () => {
    const fetchMock = openPage("/system?chart=note-density");

    await screen.findByText(/the first bar appears/);

    expect(chartRequests(fetchMock)).toEqual([
      "note-density",
      "outline-candidates",
      "knowledge-growth",
    ]);
    expect(pressed("Charts about")).toBe("Notes");
    expect(title()).toBe("Notes per 100 pages");
  });

  test("hides the period switch on a chart it does not change", async () => {
    openPage("/system?chart=note-density");
    await screen.findByText(/the first bar appears/);

    expect(screen.queryByRole("group", { name: "Period" })).toBeNull();
  });

  test("an unknown chart falls back to the first one", async () => {
    const fetchMock = openPage("/system?chart=nope");

    await screen.findByText(/150 pages in the last 30 days/);

    expect(chartRequests(fetchMock)[0]).toBe("trend");
    expect(title()).toBe("Pages per day");
  });

  test("the period switch asks for the chart with the new span", async () => {
    const fetchMock = openPage();
    await screen.findByText(/150 pages in the last 30 days/);

    fireEvent.click(screen.getByRole("button", { name: "Week" }));

    // The chart of the month stays on screen until the week arrives.
    expect(screen.getByText(/150 pages in the last 30 days/)).toBeTruthy();
    expect(document.querySelector(".slide__body")?.getAttribute("aria-busy")).toBe("true");
    await screen.findByText("30 pages in the last 7 days, on 3 days of them.");
    expect(document.querySelector(".slide__body")?.getAttribute("aria-busy")).toBe("false");
    expect(pressed("Period")).toBe("Week");
    expect(requestsTo(fetchMock, TREND).map((url) => url.searchParams.get("last_days"))).toEqual([
      "30",
      "7",
    ]);
  });

  test("takes the period from the address", async () => {
    const fetchMock = openPage("/system?last_days=365");

    await screen.findByText(/in the last 365 days/);

    expect(pressed("Period")).toBe("Year");
    expect(requestsTo(fetchMock, TREND)[0]?.searchParams.get("last_days")).toBe("365");
  });

  test.each(["0", "-7", "abc", "4000", "1.5", "1e1", "0x1F", "%207"])(
    "falls back to a month for the period %s",
    async (raw) => {
      const fetchMock = openPage(`/system?last_days=${raw}`);

      await screen.findByText(/in the last 30 days/);

      expect(requestsTo(fetchMock, TREND)[0]?.searchParams.get("last_days")).toBe("30");
    },
  );

  test("a group opens on its first chart and keeps the period", async () => {
    const fetchMock = openPage("/system?last_days=7");
    await screen.findByText(/in the last 7 days/);

    fireEvent.click(screen.getByRole("button", { name: "Materials" }));

    await waitFor(() => expect(requestsTo(fetchMock, TREND).length).toBeGreaterThan(1));
    const request = requestsTo(fetchMock, TREND)[1];
    expect(request?.searchParams.get("kind")).toBe("completed_materials");
    expect(request?.searchParams.get("last_days")).toBe("7");
    expect(pressed("Charts about")).toBe("Materials");
    expect(title()).toBe("Completed materials");
  });

  test("the overview link opens the materials one step from an outline", async () => {
    const scrollIntoView = vi.fn();
    Element.prototype.scrollIntoView = scrollIntoView;
    const fetchMock = openPage();
    fireEvent.click(await screen.findByRole("link", { name: "See them" }));

    await screen.findByText(/Every finished material is outlined/);

    expect(title()).toBe("Almost outlined");
    expect(pressed("Charts about")).toBe("Notes");
    expect(chartRequests(fetchMock)).toContain("outline-candidates");
    expect(scrollIntoView).toHaveBeenCalledOnce();
    expect(scrollIntoView.mock.contexts[0]).toBe(document.getElementById("analytics-charts"));
  });
});
