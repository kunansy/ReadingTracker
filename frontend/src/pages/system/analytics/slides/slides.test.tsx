// @vitest-environment jsdom
import { cleanup, fireEvent, screen, waitFor } from "@testing-library/react";
import { useState, type ReactElement } from "react";
import { Link } from "react-router-dom";
import { afterEach, describe, expect, test, vi } from "vitest";

import type { GetTrendResponse } from "../../../../api/schema";
import { renderAt, requestsTo, stubApi, type Reply } from "../../../../test/api";
import { ANALYTICS, span, trend } from "../../../../test/analytics";
import { ActivityCalendarSlide } from "./ActivityCalendarSlide";
import { KnowledgeGrowthSlide } from "./KnowledgeGrowthSlide";
import { NoteDensitySlide } from "./NoteDensitySlide";
import { OutlineCandidatesSlide } from "./OutlineCandidatesSlide";
import { OutlineShareSlide } from "./OutlineShareSlide";
import { ReadingProgressSlide } from "./ReadingProgressSlide";
import { TotalReadSlide } from "./TotalReadSlide";
import { TrendSlide } from "./TrendSlide";

vi.mock("../../../../api/client", async (importOriginal) => {
  const { withAbsoluteApi } = await import("../../../../test/apiClient");
  return withAbsoluteApi(importOriginal<typeof import("../../../../api/client")>);
});

const MATERIAL_ID = "018f0000-0000-7000-8000-000000000001";
const OTHER_ID = "018f0000-0000-7000-8000-000000000002";

function show(slide: ReactElement, routes: Parameters<typeof stubApi>[0], url = "/system") {
  const fetchMock = stubApi(routes);
  renderAt(slide, url);
  return fetchMock;
}

/** Like `show`, with the list of the materials held back until `titles` resolves. */
function stubApiWith(titles: Promise<Reply>, routes: Record<string, Reply>) {
  const fetchMock = stubApi(routes);
  const stubbed = fetchMock.getMockImplementation();
  fetchMock.mockImplementation(async (request: Request) => {
    if (new URL(request.url).pathname !== "/api/v1/materials/read-titles") {
      return (stubbed as NonNullable<typeof stubbed>)(request);
    }
    const { status = 200, body } = await titles;
    return new Response(JSON.stringify(body), {
      status,
      headers: { "Content-Type": "application/json" },
    });
  });
  return fetchMock;
}

function takeaway(): string | null | undefined {
  return document.querySelector(".slide__takeaway")?.textContent;
}

async function findTakeaway(): Promise<string | null | undefined> {
  await waitFor(() => expect(takeaway()).toBeTruthy());
  return takeaway();
}

function stats(): string[] {
  return [...document.querySelectorAll(".stat")].map(
    (stat) =>
      `${stat.querySelector("dt")?.textContent}: ${stat.querySelector("dd")?.firstChild?.textContent}`,
  );
}

function tableRows(): (string | null)[][] {
  return [...document.querySelectorAll("tbody tr")].map((row) =>
    [...row.children].map((cell) => cell.textContent),
  );
}

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

describe("TrendSlide", () => {
  const route = `${ANALYTICS}/trend`;

  test("leads with what was done and marks the typical day", async () => {
    show(<TrendSlide kind="reading" lastDays={30} />, { [route]: { body: trend(30, 40) } });

    expect(await findTakeaway()).toBe("600 pages in the last 30 days, on 15 days of them.");
    expect(screen.getByRole("slider", { name: "pages per day, last 30 days" })).toBeTruthy();
    expect(document.querySelector(".chart-reference-label")?.textContent).toBe("Typical day 40");
    expect(stats()).toEqual(["Total: 600", "Active days: 15", "Typical day: 40", "Best day: 40"]);
    expect(tableRows()).toHaveLength(30);
    expect(document.body.textContent).not.toMatch(/zero|lost|min\b/i);
  });

  test("an empty span invites to the next step", async () => {
    show(<TrendSlide kind="notes" lastDays={30} />, { [route]: { body: trend(30, 0) } });

    expect(await findTakeaway()).toBe("One note today starts this chart.");
    expect(stats()).toEqual(["Total: 0", "Active days: 0", "Typical day: 0"]);
    expect(document.querySelector(".chart-reference")).toBeNull();
  });

  test.each([
    ["reading", "Log a reading session and the first bar appears here."],
    ["completed_materials", "The next material you finish lands here."],
    ["repeated_materials", "Repeat a material and it shows up here."],
    ["outlined_materials", "Outline a finished material and it shows up here."],
  ] as const)("the invitation of %s", async (kind, invitation) => {
    show(<TrendSlide kind={kind} lastDays={7} />, { [route]: { body: trend(7, 0) } });

    expect(await findTakeaway()).toBe(invitation);
  });

  test("a long span is drawn by weeks, without the typical day", async () => {
    show(<TrendSlide kind="outlined_materials" lastDays={90} />, {
      [route]: { body: trend(90, 1) },
    });

    expect(await findTakeaway()).toBe("45 outlines in the last 90 days, on 45 days of them.");
    expect(screen.getByRole("slider", { name: "outlines per week, last 90 days" })).toBeTruthy();
    expect(document.querySelector(".chart-reference")).toBeNull();
    expect(tableRows()).toHaveLength(13);
  });

  test("names the days a material was completed on", async () => {
    const reply = trend(7, 10);
    const marked: GetTrendResponse = {
      ...reply,
      days: reply.days.map((day, index) => ({ ...day, has_completion: index === 5 })),
    };
    show(<TrendSlide kind="reading" lastDays={7} />, { [route]: { body: marked } });

    await findTakeaway();
    expect(document.querySelector(".chart-key")?.textContent).toBe("A material was completed");
    expect(document.querySelectorAll("path.chart-bar--highlight")).toHaveLength(1);
  });

  test("one unit is singular", async () => {
    const reply = trend(2, 1);
    show(<TrendSlide kind="notes" lastDays={2} />, { [route]: { body: reply } });

    expect(await findTakeaway()).toBe("1 note in the last 2 days, on 1 day of them.");
    expect(document.querySelector(".chart-reference")).toBeNull();
  });

  test("reports a failed request", async () => {
    show(<TrendSlide kind="reading" lastDays={30} />, {
      [route]: { status: 500, body: { detail: "boom" } },
    });

    expect((await screen.findByRole("alert")).textContent).toContain("Could not load the chart");
  });

  test("says it is loading", () => {
    show(<TrendSlide kind="reading" lastDays={30} />, { [route]: { body: trend(30) } });

    expect(screen.getByRole("status").textContent).toBe("Loading the chart…");
  });
});

describe("TotalReadSlide", () => {
  const route = `${ANALYTICS}/total-read`;
  const body = {
    dates: span(3),
    series: {
      book: [20_100, 20_140, 20_200],
      lecture: [45_000, 45_300, 45_450],
      course: [104, 104, 104],
    },
  };

  test("draws a line for every material type, as growth from zero", async () => {
    show(<TotalReadSlide lastDays={3} />, { [route]: { body } });

    expect(await findTakeaway()).toBe("Lectures grew the most: +450 minutes in 3 days.");
    expect(document.querySelectorAll("polyline.chart-line")).toHaveLength(3);
    expect(screen.getByRole("list", { name: "Series" }).querySelectorAll("button").length).toBe(3);
    expect(
      screen.getByRole("slider", { name: /Read since the start/ }).getAttribute("aria-valuetext"),
    ).toBe("Dec 19, 2026, Books, pages 100, Lectures, minutes 450, Courses, lectures 0");
    expect(tableRows()[2]).toEqual(["Dec 19, 2026", "20200", "45450", "104"]);
  });

  test("the all-time view switches to the logarithmic scale", async () => {
    show(<TotalReadSlide lastDays={3} />, { [route]: { body } });
    await findTakeaway();

    fireEvent.click(screen.getByRole("button", { name: "All-time total" }));

    expect(
      screen.getByRole("slider", { name: /logarithmic scale/ }).getAttribute("aria-valuetext"),
    ).toContain("Books, pages 20,200");
    expect(document.querySelector(".chart-key")?.textContent).toMatch(/Logarithmic scale/);

    fireEvent.click(screen.getByRole("button", { name: "Growth in the period" }));
    expect(document.querySelector(".chart-key")).toBeNull();
  });

  test("a span without reading points at the next session", async () => {
    show(<TotalReadSlide lastDays={2} />, {
      [route]: { body: { dates: span(2), series: { book: [500, 500] } } },
    });

    expect(await findTakeaway()).toBe(
      "The lines stayed level for these 2 days. The next session moves one up.",
    );
  });

  test("an empty log invites to the first session", async () => {
    show(<TotalReadSlide lastDays={2} />, { [route]: { body: { dates: span(2), series: {} } } });

    expect(await findTakeaway()).toBe("Log a reading session and the first line starts here.");
    expect(document.querySelector("svg")).toBeNull();
  });
});

describe("ReadingProgressSlide", () => {
  const route = `${ANALYTICS}/reading-progress`;
  const base = {
    "/api/v1/reading_logs/material-reading-now": { body: { material_id: MATERIAL_ID } },
    "/api/v1/materials/read-titles": {
      body: { items: { [MATERIAL_ID]: "SICP", [OTHER_ID]: "Clean Architecture" } },
    },
  };
  const days = span(3).map((date, index) => ({ date, total: 120 + index * 100 }));

  test("shows the material being read now", async () => {
    const fetchMock = show(<ReadingProgressSlide lastDays={30} />, {
      ...base,
      [route]: { body: { pages: 640, days } },
    });

    expect(await findTakeaway()).toBe("50% done. 320 to the finish.");
    const [request] = requestsTo(fetchMock, route);
    expect(request?.searchParams.get("material_id")).toBe(MATERIAL_ID);
    expect(request?.searchParams.get("last_days")).toBe("30");
    expect(document.querySelector(".chart-reference-label")?.textContent).toBe(
      "Whole material 640",
    );
    expect(stats()).toEqual(["Done: 320", "Progress: 50%", "To the finish: 320"]);
    await waitFor(() =>
      expect(screen.getByRole<HTMLInputElement>("combobox", { name: "Material" }).value).toBe(
        "SICP",
      ),
    );
  });

  test("the material in the address wins over the one being read", async () => {
    const fetchMock = show(
      <ReadingProgressSlide lastDays={7} />,
      { ...base, [route]: { body: { pages: 320, days } } },
      `/system?chart=reading-progress&material_id=${OTHER_ID}`,
    );

    expect(await findTakeaway()).toBe("Finished: all 320 done.");
    expect(requestsTo(fetchMock, route)[0]?.searchParams.get("material_id")).toBe(OTHER_ID);
  });

  test("a material the address names and the tracker does not know is ignored", async () => {
    const fetchMock = show(
      <ReadingProgressSlide lastDays={30} />,
      { ...base, [route]: { body: { pages: 640, days } } },
      "/system?chart=reading-progress&material_id=nope",
    );

    expect(await findTakeaway()).toBe("50% done. 320 to the finish.");
    expect(
      requestsTo(fetchMock, route).map((request) => request.searchParams.get("material_id")),
    ).toEqual([MATERIAL_ID]);
  });

  test("the material of the address waits for the list it is checked against", async () => {
    let release: (reply: Reply) => void = () => undefined;
    const titles = new Promise<Reply>((resolve) => {
      release = resolve;
    });
    const fetchMock = stubApiWith(titles, {
      "/api/v1/reading_logs/material-reading-now":
        base["/api/v1/reading_logs/material-reading-now"],
      [route]: { body: { pages: 320, days } },
    });
    renderAt(
      <ReadingProgressSlide lastDays={7} />,
      `/system?chart=reading-progress&material_id=${OTHER_ID}`,
    );

    await waitFor(() =>
      expect(requestsTo(fetchMock, "/api/v1/reading_logs/material-reading-now")).toHaveLength(1),
    );
    expect(screen.getByRole("status").textContent).toBe("Loading the material…");
    expect(requestsTo(fetchMock, route)).toHaveLength(0);

    release(base["/api/v1/materials/read-titles"]);

    expect(await findTakeaway()).toBe("Finished: all 320 done.");
    expect(requestsTo(fetchMock, route)[0]?.searchParams.get("material_id")).toBe(OTHER_ID);
  });

  test("an unfinished material is never shown as wholly done", async () => {
    show(<ReadingProgressSlide lastDays={30} />, {
      ...base,
      [route]: { body: { pages: 2000, days: [{ date: span(1)[0], total: 1997 }] } },
    });

    expect(await findTakeaway()).toBe("99% done. 3 to the finish.");
    expect(stats()).toEqual(["Done: 1,997", "Progress: 99%", "To the finish: 3"]);
  });

  function Switches() {
    const [lastDays, setLastDays] = useState(30);
    return (
      <>
        <button type="button" onClick={() => setLastDays(7)}>
          Week
        </button>
        <Link to={`?material_id=${OTHER_ID}`}>Other material</Link>
        <ReadingProgressSlide lastDays={lastDays} />
      </>
    );
  }

  function showSwitches() {
    return show(<Switches />, {
      ...base,
      [route]: (request) => {
        const query = new URL(request.url).searchParams;
        const pages = query.get("material_id") === OTHER_ID ? 320 : 640;
        return { body: { pages: query.get("last_days") === "7" ? pages * 2 : pages, days } };
      },
    });
  }

  test("another period keeps the chart of the material on screen, marked as busy", async () => {
    showSwitches();
    expect(await findTakeaway()).toBe("50% done. 320 to the finish.");
    expect(document.querySelector(".slide__body")?.getAttribute("aria-busy")).toBe("false");

    fireEvent.click(screen.getByRole("button", { name: "Week" }));

    expect(takeaway()).toBe("50% done. 320 to the finish.");
    expect(document.querySelector(".slide__body")?.getAttribute("aria-busy")).toBe("true");
    await waitFor(() => expect(takeaway()).toBe("25% done. 960 to the finish."));
    expect(document.querySelector(".slide__body")?.getAttribute("aria-busy")).toBe("false");
  });

  test("another material does not pass the chart of the first one for its own", async () => {
    showSwitches();
    await findTakeaway();

    fireEvent.click(screen.getByRole("link", { name: "Other material" }));

    expect(takeaway()).toBeUndefined();
    expect(screen.getByRole("status").textContent).toBe("Loading the chart…");
    expect(await findTakeaway()).toBe("Finished: all 320 done.");
  });

  test("a material without sessions invites to the first one", async () => {
    show(<ReadingProgressSlide lastDays={30} />, {
      ...base,
      [route]: { body: { pages: 640, days: [] } },
    });

    expect(await findTakeaway()).toBe(
      "Log the first session of this material and the progress starts here.",
    );
  });

  test("asks to choose a material when nothing is being read", async () => {
    const fetchMock = show(<ReadingProgressSlide lastDays={30} />, {
      ...base,
      "/api/v1/reading_logs/material-reading-now": { body: { material_id: null } },
    });

    expect(await findTakeaway()).toBe("Choose a material to see its progress.");
    expect(requestsTo(fetchMock, route)).toHaveLength(0);
  });

  test("reports that the material being read did not load", async () => {
    const fetchMock = show(<ReadingProgressSlide lastDays={30} />, {
      ...base,
      "/api/v1/reading_logs/material-reading-now": { status: 500, body: { detail: "boom" } },
    });

    expect((await screen.findByRole("alert")).textContent).toContain(
      "Could not load the material being read",
    );
    expect(screen.queryByText("Choose a material to see its progress.")).toBeNull();
    expect(requestsTo(fetchMock, route)).toHaveLength(0);
  });

  test("reports that the materials did not load", async () => {
    show(<ReadingProgressSlide lastDays={30} />, {
      ...base,
      "/api/v1/materials/read-titles": { status: 500, body: { detail: "boom" } },
      [route]: { body: { pages: 640, days } },
    });

    expect((await screen.findByRole("alert")).textContent).toContain(
      "Could not load the materials",
    );
  });
});

describe("ActivityCalendarSlide", () => {
  const route = `${ANALYTICS}/activity-calendar`;

  test("counts the days of reading and of notes", async () => {
    show(<ActivityCalendarSlide />, {
      [route]: {
        body: {
          start: "2025-12-14",
          stop: "2026-12-19",
          days: [
            { date: "2026-12-19", pages: 40, notes: 1 },
            { date: "2026-12-18", pages: 10, notes: 0 },
          ],
        },
      },
    });

    expect(await findTakeaway()).toBe("2 days of reading and 1 day with notes in the last year.");
    expect(document.querySelectorAll("circle.heatmap-note")).toHaveLength(1);
    expect(tableRows()).toEqual([
      ["Dec 19, 2026", "40", "1"],
      ["Dec 18, 2026", "10", "0"],
    ]);
  });

  test("an empty year says what colours a square", async () => {
    show(<ActivityCalendarSlide />, {
      [route]: { body: { start: "2025-12-14", stop: "2026-12-19", days: [] } },
    });

    expect(await findTakeaway()).toBe("Every day you read or write a note colours a square here.");
  });
});

describe("KnowledgeGrowthSlide", () => {
  const route = `${ANALYTICS}/knowledge-growth`;

  test("plots the growth in the span and keeps the totals beside it", async () => {
    show(<KnowledgeGrowthSlide lastDays={3} />, {
      [route]: {
        body: {
          dates: span(3),
          notes: [1420, 1421, 1425],
          links: [610, 610, 612],
          cards: [96, 96, 97],
        },
      },
    });

    expect(await findTakeaway()).toBe("+5 notes, +2 links and +1 card in the last 3 days.");
    expect(screen.getByRole("slider").getAttribute("aria-valuetext")).toBe(
      "Dec 19, 2026, Notes 5, Linked notes 2, Cards 1",
    );
    expect(stats()).toEqual([
      "Notes in total: 1,425",
      "Linked notes in total: 612",
      "Cards in total: 97",
    ]);
    expect(tableRows()[0]).toEqual(["Dec 17, 2026", "1420", "610", "96"]);
  });

  test("a quiet span points at the next note", async () => {
    show(<KnowledgeGrowthSlide lastDays={2} />, {
      [route]: {
        body: { dates: span(2), notes: [1420, 1420], links: [610, 610], cards: [96, 96] },
      },
    });

    expect(await findTakeaway()).toBe(
      "Your knowledge base holds 1,420 notes. The next one moves the line up.",
    );
  });

  test("an empty base starts from zero", async () => {
    show(<KnowledgeGrowthSlide lastDays={2} />, {
      [route]: { body: { dates: [], notes: [], links: [], cards: [] } },
    });

    expect(await findTakeaway()).toBe(
      "Your knowledge base holds 0 notes. The next one moves the line up.",
    );
  });
});

describe("NoteDensitySlide", () => {
  const route = `${ANALYTICS}/note-density`;

  test("names the best month and marks it", async () => {
    show(<NoteDensitySlide />, {
      [route]: {
        body: {
          months: [
            { month: "2026-10-01", notes: 2, pages: 400, notes_per_100_pages: 0.5 },
            { month: "2026-11-01", notes: 12, pages: 600, notes_per_100_pages: 2 },
            { month: "2026-12-01", notes: 0, pages: 300, notes_per_100_pages: 0 },
          ],
          by_type: [
            { material_type: "book", notes: 61, pages: 3240, notes_per_100_pages: 1.88 },
            { material_type: "lecture", notes: 9, pages: 5120, notes_per_100_pages: 0.18 },
          ],
        },
      },
    });

    expect(await findTakeaway()).toBe("Best month: 2 notes per 100 pages in Nov 2026.");
    expect(document.querySelectorAll("path.chart-bar--highlight")).toHaveLength(1);
    expect(document.querySelector(".chart-key")?.textContent).toBe("Your best month");
    expect(stats()).toEqual(["Books: 1.88", "Lectures: 0.18"]);
    expect(document.querySelector(".stat__note")?.textContent).toBe("per 100 pages");
    expect(tableRows()[1]).toEqual(["Nov 2026", "12", "600", "2"]);
  });

  test("months without notes invite to write one", async () => {
    show(<NoteDensitySlide />, {
      [route]: {
        body: {
          months: [{ month: "2026-12-01", notes: 0, pages: 300, notes_per_100_pages: 0 }],
          by_type: [],
        },
      },
    });

    expect(await findTakeaway()).toBe(
      "Write a note about what you read this month and the first bar appears.",
    );
    expect(document.querySelector(".chart-key")).toBeNull();
  });
});

describe("OutlineCandidatesSlide", () => {
  const route = `${ANALYTICS}/outline-candidates`;
  const candidate = (id: string, title: string, notes: number) => ({
    material_id: id,
    title,
    material_type: "book",
    notes_count: notes,
    completed_at: "2026-12-01T10:00:00Z",
  });

  test("lists the materials with a way to add a note", async () => {
    show(<OutlineCandidatesSlide />, {
      [route]: {
        body: { items: [candidate(MATERIAL_ID, "SICP", 7), candidate(OTHER_ID, "Clean Code", 0)] },
      },
    });

    expect(await findTakeaway()).toBe(
      "1 material here already has notes: an outline is one step away.",
    );
    expect(screen.getByRole("link", { name: "SICP" }).getAttribute("href")).toBe(
      `/materials/completed/${MATERIAL_ID}`,
    );
    expect(
      screen.getAllByRole("link", { name: "Add a note" }).map((link) => link.getAttribute("href")),
    ).toEqual([`/notes/add?material_id=${MATERIAL_ID}`, `/notes/add?material_id=${OTHER_ID}`]);
    expect(
      [...document.querySelectorAll(".candidate__meta")].map((meta) => meta.textContent),
    ).toEqual(["7 notes · finished Dec 1, 2026", "No notes yet · finished Dec 1, 2026"]);
  });

  test("several started materials are counted in the plural", async () => {
    show(<OutlineCandidatesSlide />, {
      [route]: {
        body: { items: [candidate(MATERIAL_ID, "SICP", 7), candidate(OTHER_ID, "Clean Code", 1)] },
      },
    });

    expect(await findTakeaway()).toBe(
      "2 materials here already have notes: an outline is one step away.",
    );
  });

  test("materials without notes need one to start", async () => {
    show(<OutlineCandidatesSlide />, {
      [route]: { body: { items: [candidate(MATERIAL_ID, "SICP", 0)] } },
    });

    expect(await findTakeaway()).toBe(
      "Fresh from the shelf: one note is enough to start an outline.",
    );
  });

  test("nothing left to outline is good news", async () => {
    show(<OutlineCandidatesSlide />, { [route]: { body: { items: [] } } });

    expect(await findTakeaway()).toBe(
      "Every finished material is outlined. The next one you finish lands here.",
    );
  });
});

describe("OutlineShareSlide", () => {
  const route = `${ANALYTICS}/outline-share`;

  test("shows the outlined share of every type", async () => {
    show(<OutlineShareSlide />, {
      [route]: {
        body: {
          items: [
            { material_type: "book", outlined: 47, total: 111 },
            { material_type: "audiobook", outlined: 0, total: 3 },
          ],
        },
      },
    });

    expect(await findTakeaway()).toBe(
      "47 materials outlined so far. Each new outline moves a bar to the right.",
    );
    expect(
      [...document.querySelectorAll<HTMLElement>(".share__fill")].map((fill) => fill.style.width),
    ).toEqual(["42%", "0%"]);
    expect(
      [...document.querySelectorAll(".share__value")].map((value) => value.textContent),
    ).toEqual(["47 of 11142%", "0 of 30%"]);
    expect(tableRows()).toEqual([
      ["Books", "47", "111", "42"],
      ["Audiobooks", "0", "3", "0"],
    ]);
  });

  test("a share is rounded down, and up only from nothing", async () => {
    show(<OutlineShareSlide />, {
      [route]: {
        body: {
          items: [
            { material_type: "book", outlined: 199, total: 200 },
            { material_type: "lecture", outlined: 1, total: 400 },
          ],
        },
      },
    });

    await findTakeaway();
    expect(
      [...document.querySelectorAll(".share__percent")].map((value) => value.textContent),
    ).toEqual(["99%", "1%"]);
  });

  test("no outlines yet point at the first one", async () => {
    show(<OutlineShareSlide />, {
      [route]: { body: { items: [{ material_type: "book", outlined: 0, total: 0 }] } },
    });

    expect(await findTakeaway()).toBe("The first outline starts the first bar.");
  });

  test("no completed materials say when the chart appears", async () => {
    show(<OutlineShareSlide />, { [route]: { body: { items: [] } } });

    expect(await findTakeaway()).toBe("Finish a material and its outline share appears here.");
  });
});
