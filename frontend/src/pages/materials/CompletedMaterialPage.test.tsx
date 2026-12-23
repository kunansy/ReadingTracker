// @vitest-environment jsdom
import { cleanup, fireEvent, screen, waitFor } from "@testing-library/react";
import { Route, Routes } from "react-router-dom";
import { afterEach, describe, expect, it, vi } from "vitest";

import type { MaterialStatistics } from "../../api/schema";
import { ContextMenuProvider } from "../../contexts/ContextMenuContext";
import { renderAt, requestsTo, stubApi, type Reply } from "../../test/api";
import { AWARD_PATH, toastLines, withToaster } from "../../test/toaster";
import { CompletedMaterialPage } from "./CompletedMaterialPage";

vi.mock("../../api/client", async (importOriginal) => {
  const { withAbsoluteApi } = await import("../../test/apiClient");
  return withAbsoluteApi(importOriginal<typeof import("../../api/client")>);
});

const MATERIAL_ID = "11111111-1111-4111-8111-111111111111";

const STATISTICS: MaterialStatistics = {
  material: {
    material_id: MATERIAL_ID,
    title: "War and Peace",
    authors: "Tolstoy",
    pages: 1200,
    material_type: "book",
    tags: ["classic", "novel"],
    link: null,
    added_at: "2026-01-01T00:00:00Z",
    is_outlined: false,
    started_at: "2026-01-02T00:00:00Z",
    completed_at: "2026-01-12T00:00:00Z",
    sort_key: "2026-01-01T00:00:00.000000$$1",
  },
  started_at: "2026-01-02",
  completed_at: "2026-02-10",
  duration: 40,
  lost_time: 5,
  total: 1200,
  min_record: null,
  max_record: null,
  mean: 30,
  notes_count: 12,
  remaining_pages: null,
  remaining_days: null,
  total_reading_duration: "1 months, 10 days",
  would_be_completed: null,
  percent_completed: 100,
};

type Route = Parameters<typeof stubApi>[0][string];

function renderPage(materialId: string, reply: Reply, outline: Route = { status: 204 }) {
  const fetchMock = stubApi({
    [`/api/v1/materials/completed/${materialId}`]: reply,
    [`POST /api/v1/materials/${materialId}/outline`]: outline,
  });
  renderAt(
    <ContextMenuProvider>
      <Routes>
        <Route
          path="/materials/completed/:materialId"
          element={withToaster(<CompletedMaterialPage />)}
        />
      </Routes>
    </ContextMenuProvider>,
    `/materials/completed/${materialId}`,
  );
  return fetchMock;
}

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

describe("CompletedMaterialPage", () => {
  it("shows the material and how it was read", async () => {
    renderPage(MATERIAL_ID, { body: { statistics: STATISTICS } });

    expect(await screen.findByText("Title: «War and Peace»")).toBeTruthy();
    expect(screen.getByText("Author: Tolstoy")).toBeTruthy();
    expect(screen.getByText("Tags: classic, novel")).toBeTruthy();
    expect(screen.getByText("Completed at: 2026-02-10")).toBeTruthy();
    expect(screen.getByText("Total duration: 1 months, 10 days")).toBeTruthy();
    expect(screen.getByText("Notes count: 12")).toBeTruthy();
    expect(screen.getByRole("button", { name: "Outline" })).toBeTruthy();
  });

  it("reports the outline and stores what it has earned", async () => {
    const fetchMock = renderPage(MATERIAL_ID, { body: { statistics: STATISTICS } });

    fireEvent.click(await screen.findByRole("button", { name: "Outline" }));

    await waitFor(() => expect(requestsTo(fetchMock, AWARD_PATH)).toHaveLength(1));
    expect(toastLines()).toEqual(["Outline done."]);
  });

  it("reminds of the outline of a material with notes", async () => {
    renderPage(MATERIAL_ID, { body: { statistics: STATISTICS } });

    expect(await screen.findByText("12 notes written: the outline is one step away.")).toBeTruthy();
  });

  it("does not take a second outline while the first one is being saved", async () => {
    renderPage(
      MATERIAL_ID,
      { body: { statistics: STATISTICS } },
      () => new Promise<Reply>(() => undefined),
    );
    const button = await screen.findByRole<HTMLButtonElement>("button", { name: "Outline" });
    expect(button.disabled).toBe(false);

    fireEvent.click(button);

    await waitFor(() => expect(button.disabled).toBe(true));
  });

  it("does not offer to outline an outlined material", async () => {
    const outlined = { ...STATISTICS, material: { ...STATISTICS.material, is_outlined: true } };
    renderPage(MATERIAL_ID, { body: { statistics: outlined } });

    expect(await screen.findByText("Is outlined: Yes")).toBeTruthy();
    expect(screen.queryByRole("button", { name: "Outline" })).toBeNull();
  });

  it("says the material is not found on 404", async () => {
    renderPage(MATERIAL_ID, { status: 404, body: { detail: "Material not found" } });

    expect(await screen.findByText("No completed material found")).toBeTruthy();
  });

  it("shows another failure as an error", async () => {
    renderPage(MATERIAL_ID, { status: 500, body: { detail: "Database error" } });

    expect(await screen.findByText("Database error")).toBeTruthy();
    expect(screen.queryByText("No completed material found")).toBeNull();
  });

  it("refuses an id that is not a UUID without asking the server", () => {
    const fetchMock = renderPage("not-a-uuid", { body: { statistics: STATISTICS } });

    expect(screen.getByText("Invalid material id")).toBeTruthy();
    expect(fetchMock).not.toHaveBeenCalled();
  });
});
