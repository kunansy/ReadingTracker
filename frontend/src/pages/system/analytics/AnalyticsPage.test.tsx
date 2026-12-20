// @vitest-environment jsdom
import { cleanup, fireEvent, screen, waitFor } from "@testing-library/react";
import { afterEach, describe, expect, test, vi } from "vitest";

import { renderAt, requestsTo, stubApi } from "../../../test/api";
import { AnalyticsPage } from "./AnalyticsPage";
import { ANALYTICS, OVERVIEW, span, trend } from "./fixtures";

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
    [`${ANALYTICS}/note-density`]: { body: { months: [], by_type: [] } },
    [`${ANALYTICS}/outline-candidates`]: { body: { items: [] } },
  });
  renderAt(<AnalyticsPage />, url);
  return fetchMock;
}

function chartRequests(fetchMock: ReturnType<typeof stubApi>): string[] {
  return fetchMock.mock.calls
    .map(([request]) => new URL(request.url).pathname)
    .filter((path) => path !== `${ANALYTICS}/overview`)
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

  test("asks for the overview and for one chart at the start", async () => {
    const fetchMock = openPage();

    await screen.findByText("150 pages in the last 30 days, on 15 days of them.");

    expect(chartRequests(fetchMock)).toEqual(["trend"]);
    expect(requestsTo(fetchMock, `${ANALYTICS}/overview`)).toHaveLength(1);
    const [request] = requestsTo(fetchMock, TREND);
    expect(request?.searchParams.get("kind")).toBe("reading");
    expect(request?.searchParams.get("last_days")).toBe("30");
    expect(title()).toBe("Pages per day");
    expect(pressed("Charts about")).toBe("Reading");
    expect(pressed("Period")).toBe("Month");
  });

  test("asks for the next chart only when it is flipped to", async () => {
    const fetchMock = openPage();
    await screen.findByText(/150 pages in the last 30 days/);
    expect(requestsTo(fetchMock, TOTAL_READ)).toHaveLength(0);

    fireEvent.click(screen.getByRole("button", { name: "Next chart" }));

    await screen.findByText("Books grew the most: +29 pages in 30 days.");
    expect(chartRequests(fetchMock)).toEqual(["trend", "total-read"]);
    expect(title()).toBe("Total read by type");
  });

  test("a chart seen before comes from the cache", async () => {
    const fetchMock = openPage();
    await screen.findByText(/150 pages in the last 30 days/);

    fireEvent.click(screen.getByRole("button", { name: "Next chart" }));
    await screen.findByText(/Books grew the most/);
    fireEvent.click(screen.getByRole("button", { name: "Previous chart" }));
    await screen.findByText(/150 pages in the last 30 days/);

    expect(chartRequests(fetchMock)).toEqual(["trend", "total-read"]);
  });

  test("opens the chart named in the address, with its group", async () => {
    const fetchMock = openPage("/system?chart=note-density");

    await screen.findByText(/the first bar appears/);

    expect(chartRequests(fetchMock)).toEqual(["note-density"]);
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

    expect(chartRequests(fetchMock)).toEqual(["trend"]);
  });

  test("the period switch asks for the chart with the new span", async () => {
    const fetchMock = openPage();
    await screen.findByText(/150 pages in the last 30 days/);

    fireEvent.click(screen.getByRole("button", { name: "Week" }));

    // The chart of the month stays on screen until the week arrives.
    expect(screen.getByText(/150 pages in the last 30 days/)).toBeTruthy();
    await screen.findByText("30 pages in the last 7 days, on 3 days of them.");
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

  test.each(["0", "-7", "abc", "4000", "1.5"])(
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

    await waitFor(() => expect(requestsTo(fetchMock, TREND)).toHaveLength(2));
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
