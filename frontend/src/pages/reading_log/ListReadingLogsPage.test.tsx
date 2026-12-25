// @vitest-environment jsdom
import { cleanup, fireEvent, screen } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";

import type { ListReadingLogsResponse } from "../../api/schema";
import { renderAt, requestsTo, stubApi, type Reply } from "../../test/api";
import { ListReadingLogsPage } from "./ListReadingLogsPage";

vi.mock("../../api/client", async (importOriginal) => {
  const { withAbsoluteApi } = await import("../../test/apiClient");
  return withAbsoluteApi(importOriginal<typeof import("../../api/client")>);
});

const MATERIAL_ID = "11111111-1111-4111-8111-111111111111";
const LOGS_PATH = "/api/v1/reading_logs/";
const TITLES_PATH = "/api/v1/materials/read-titles";

function log(date: string, count: number, logId: string) {
  return { log_id: logId, material_id: MATERIAL_ID, date, count };
}

const PAGE_SIZE = 20;

function day(index: number): string {
  return `2026-01-${String(PAGE_SIZE + 1 - index).padStart(2, "0")}`;
}

function logId(index: number): string {
  return `00000000-0000-4000-8000-${String(index).padStart(12, "0")}`;
}

const FIRST_PAGE: ListReadingLogsResponse = {
  items: Array.from({ length: PAGE_SIZE }, (_, index) => log(day(index), 30 + index, logId(index))),
  total_count: PAGE_SIZE + 1,
  next_token: "page-2",
};
const SECOND_PAGE: ListReadingLogsResponse = {
  items: [log(day(PAGE_SIZE), 7, logId(PAGE_SIZE))],
  total_count: PAGE_SIZE + 1,
  next_token: null,
};

function stub(logs: Reply | ((request: Request) => Reply), titles: Reply = TITLES) {
  return stubApi({ [LOGS_PATH]: logs, [TITLES_PATH]: titles });
}

const TITLES: Reply = { body: { items: { [MATERIAL_ID]: "War and Peace" } } };

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

describe("ListReadingLogsPage", () => {
  it("lists the records with their place in the whole log", async () => {
    stub({ body: FIRST_PAGE });
    renderAt(<ListReadingLogsPage />, "/reading_log");

    expect(await screen.findByText("Date: 2026-01-21")).toBeTruthy();
    expect(screen.getByText("1 / 21")).toBeTruthy();
    expect(screen.getByText("20 / 21")).toBeTruthy();
    expect(screen.getByText("Count: 30")).toBeTruthy();
    expect(screen.getAllByText("Title: «War and Peace»")).toHaveLength(PAGE_SIZE);
  });

  it("marks only the records of a reread", async () => {
    const reread = { ...log("2026-03-02", 40, logId(1)), reread_id: logId(99) };
    const first = { ...log("2026-01-02", 30, logId(2)), reread_id: null };
    stub({ body: { items: [reread, first], total_count: 2, next_token: null } });
    renderAt(<ListReadingLogsPage />, "/reading_log");

    const marked = (await screen.findByText("Date: 2026-03-02")).closest(".record");

    expect(marked?.querySelector(".record__reread")?.textContent).toBe("reread");
    expect(document.querySelectorAll(".record__reread")).toHaveLength(1);
    expect(document.querySelector(".material-card__badge")).toBeNull();
  });

  it("continues the numbering on the next page", async () => {
    const fetchMock = stub((request) =>
      new URL(request.url).searchParams.get("next_token") === "page-2"
        ? { body: SECOND_PAGE }
        : { body: FIRST_PAGE },
    );
    renderAt(<ListReadingLogsPage />, "/reading_log");
    await screen.findByText("Date: 2026-01-21");

    fireEvent.click(screen.getAllByRole("button", { name: "Next »" })[0]!);

    expect(await screen.findByText("Date: 2026-01-01")).toBeTruthy();
    expect(screen.getByText("21 / 21")).toBeTruthy();
    expect(requestsTo(fetchMock, LOGS_PATH)).toHaveLength(2);
  });

  it("asks for the log of the material in the URL", async () => {
    const fetchMock = stub({ body: FIRST_PAGE });
    renderAt(<ListReadingLogsPage />, `/reading_log?material_id=${MATERIAL_ID}`);

    await screen.findByText("Date: 2026-01-21");

    expect(requestsTo(fetchMock, LOGS_PATH)[0]?.searchParams.get("material_id")).toBe(MATERIAL_ID);
    expect(screen.getByLabelText<HTMLInputElement>("Material").value).toBe("War and Peace");
  });

  it("asks for the log of the dates in the URL", async () => {
    const fetchMock = stub({ body: FIRST_PAGE });
    renderAt(<ListReadingLogsPage />, "/reading_log?from_date=2026-01-02&to_date=2026-01-21");

    await screen.findByText("Date: 2026-01-21");

    const query = requestsTo(fetchMock, LOGS_PATH)[0]?.searchParams;
    expect(query?.get("from_date")).toBe("2026-01-02");
    expect(query?.get("to_date")).toBe("2026-01-21");
    expect(screen.getByLabelText<HTMLInputElement>("From date").value).toBe("2026-01-02");
    expect(screen.getByLabelText<HTMLInputElement>("To date").value).toBe("2026-01-21");
  });

  it("sends no dates when none are chosen", async () => {
    const fetchMock = stub({ body: FIRST_PAGE });
    renderAt(<ListReadingLogsPage />, "/reading_log");

    await screen.findByText("Date: 2026-01-21");

    const query = requestsTo(fetchMock, LOGS_PATH)[0]?.searchParams;
    expect(query?.has("from_date")).toBe(false);
    expect(query?.has("to_date")).toBe(false);
  });

  it("returns to the first page of the chosen dates and keeps the material", async () => {
    const fetchMock = stub((request) =>
      new URL(request.url).searchParams.get("next_token") === "page-2"
        ? { body: SECOND_PAGE }
        : { body: FIRST_PAGE },
    );
    renderAt(<ListReadingLogsPage />, `/reading_log?material_id=${MATERIAL_ID}`);
    await screen.findByText("Date: 2026-01-21");
    fireEvent.click(screen.getAllByRole("button", { name: "Next »" })[0]!);
    await screen.findByText("21 / 21");

    fireEvent.change(screen.getByLabelText("From date"), { target: { value: "2026-01-02" } });

    expect(await screen.findByText("1 / 21")).toBeTruthy();
    const query = requestsTo(fetchMock, LOGS_PATH).at(-1)?.searchParams;
    expect(query?.get("from_date")).toBe("2026-01-02");
    expect(query?.get("material_id")).toBe(MATERIAL_ID);
    expect(query?.has("next_token")).toBe(false);
    expect(screen.getByLabelText<HTMLInputElement>("To date").min).toBe("2026-01-02");
  });

  it("says so when there are no records", async () => {
    stub({ body: { items: [], total_count: 0, next_token: null } });
    renderAt(<ListReadingLogsPage />, "/reading_log");

    expect(await screen.findByText("No reading logs found")).toBeTruthy();
  });

  it("shows why the log did not load", async () => {
    stub({ status: 500, body: { detail: "Database error" } });
    renderAt(<ListReadingLogsPage />, "/reading_log");

    expect((await screen.findByRole("alert")).textContent).toBe("Database error");
    expect(screen.queryByText("No reading logs found")).toBeNull();
  });

  it("shows why the material titles did not load", async () => {
    stub({ body: FIRST_PAGE }, { status: 500, body: { detail: "Database error" } });
    renderAt(<ListReadingLogsPage />, "/reading_log");

    expect(await screen.findByText("Error: Database error")).toBeTruthy();
  });
});
