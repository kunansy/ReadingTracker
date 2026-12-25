// @vitest-environment jsdom
import { cleanup, fireEvent, screen, waitFor } from "@testing-library/react";
import { Route, Routes, useLocation } from "react-router-dom";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import type { ListRereadingMaterialsResponse, RereadingItem } from "../../api/schema";
import { ContextMenuProvider } from "../../contexts/ContextMenuContext";
import { factValues } from "../../test/facts";
import { renderAt, requestsTo, stubApi, type Reply } from "../../test/api";
import { ListRereadingMaterialsPage } from "./ListRereadingMaterialsPage";

vi.mock("../../api/client", async (importOriginal) => {
  const { withAbsoluteApi } = await import("../../test/apiClient");
  return withAbsoluteApi(importOriginal<typeof import("../../api/client")>);
});

const MATERIAL_ID = "11111111-1111-4111-8111-111111111111";
const OTHER_ID = "22222222-2222-4222-8222-222222222222";
const LIST_PATH = "/api/v1/materials/rereading";
const COMPLETE_PATH = `/api/v1/materials/${MATERIAL_ID}/rereads/complete`;
const COMPLETE = `POST ${COMPLETE_PATH}`;
const TODAY = "2026-03-15T12:00:00";
const COMPLETED = { body: { is_deleted: false, completed_at: "2026-03-15" } };
const DELETED = { body: { is_deleted: true, completed_at: null } };
const NOT_READ_TO_THE_END = "Reread is not read to the end: pages reread 300, material pages 1200";

function item(fields: Partial<RereadingItem> = {}): RereadingItem {
  return {
    reread_id: "33333333-3333-4333-8333-333333333333",
    material_id: MATERIAL_ID,
    title: "War and Peace",
    authors: "Tolstoy",
    material_type: "book",
    pages: 1200,
    started_at: "2026-03-01",
    pages_read: 300,
    percent_read: 25,
    ...fields,
  };
}

function page(items: RereadingItem[] = [item()]): ListRereadingMaterialsResponse {
  return { items, total_count: items.length, next_token: null };
}

function AddReadingLogStub() {
  const { from } = useLocation().state as { from: string };
  return <p>Add reading log page, back to {from}</p>;
}

function renderPage(routes: Parameters<typeof stubApi>[0]) {
  const fetchMock = stubApi(routes);
  renderAt(
    <ContextMenuProvider>
      <Routes>
        <Route path="/materials/rereading" element={<ListRereadingMaterialsPage />} />
        <Route path="/reading_logs/add" element={<AddReadingLogStub />} />
      </Routes>
    </ContextMenuProvider>,
    "/materials/rereading",
  );
  return fetchMock;
}

function dialogButton(name: string): HTMLButtonElement {
  const button = Array.from(document.querySelectorAll<HTMLButtonElement>("dialog button")).find(
    (candidate) => candidate.textContent === name,
  );
  if (!button) {
    throw new Error(`dialog button not found: ${name}`);
  }
  return button;
}

function completionDate(): HTMLInputElement {
  const input = document.querySelector<HTMLInputElement>("#complete-reread-date");
  if (!input) {
    throw new Error("date input not found");
  }
  return input;
}

async function openComplete() {
  fireEvent.click(await screen.findByRole("button", { name: "Complete" }));
}

async function openCancel() {
  fireEvent.click(await screen.findByRole("button", { name: "Cancel reread" }));
}

function completeRequest(fetchMock: ReturnType<typeof stubApi>): Request | undefined {
  return fetchMock.mock.calls
    .map(([sent]) => sent)
    .find((sent) => new URL(sent.url).pathname === COMPLETE_PATH);
}

const showModal = vi.fn();
const close = vi.fn();

beforeEach(() => {
  showModal.mockClear();
  close.mockClear();
  HTMLDialogElement.prototype.showModal = showModal;
  HTMLDialogElement.prototype.close = close;
});

afterEach(() => {
  cleanup();
  vi.useRealTimers();
  vi.unstubAllGlobals();
  vi.unstubAllEnvs();
});

describe("ListRereadingMaterialsPage", () => {
  it("shows what is known about a material being reread", async () => {
    renderPage({ [LIST_PATH]: { body: page() } });

    expect(await screen.findByRole("heading", { name: "War and Peace" })).toBeTruthy();
    expect(screen.getByText("Tolstoy")).toBeTruthy();
    expect(screen.getByText("book")).toBeTruthy();
    expect(screen.getByText("1 / 1")).toBeTruthy();
    expect(factValues("Pages")).toEqual(["1200"]);
    expect(factValues("Started")).toEqual(["2026-03-01"]);
    expect(factValues("Pages completed")).toEqual(["300"]);
  });

  it("shows the progress of the reread and what is left of it", async () => {
    renderPage({ [LIST_PATH]: { body: page() } });

    const bar = await screen.findByRole("progressbar", { name: "Read: War and Peace" });

    expect(bar.getAttribute("aria-valuetext")).toBe("25% read");
    expect(screen.getByText("900 pages left.")).toBeTruthy();
  });

  it("promises nothing left of a reread that went past the end of the material", async () => {
    const shortened = item({ pages: 40, pages_read: 50, percent_read: 125 });
    renderPage({ [LIST_PATH]: { body: page([shortened]) } });

    const bar = await screen.findByRole("progressbar", { name: "Read: War and Peace" });

    expect(bar.getAttribute("aria-valuetext")).toBe("125% read");
    expect(screen.queryByText(/left/)).toBeNull();
  });

  it("counts a lecture in minutes", async () => {
    const lecture = item({ material_type: "lecture", pages: 90, pages_read: 30, percent_read: 33 });
    renderPage({ [LIST_PATH]: { body: page([lecture]) } });

    await screen.findByRole("heading", { name: "War and Peace" });

    expect(factValues("Minutes completed")).toEqual(["30"]);
    expect(screen.getByText("60 minutes left.")).toBeTruthy();
  });

  it("shows the same start day west of UTC", async () => {
    vi.stubEnv("TZ", "America/New_York");
    renderPage({ [LIST_PATH]: { body: page() } });

    await screen.findByText("Started");

    expect(factValues("Started")).toEqual(["2026-03-01"]);
  });

  it("asks for the first page from the newest reread", async () => {
    const fetchMock = renderPage({ [LIST_PATH]: { body: page() } });
    await screen.findByRole("heading", { name: "War and Peace" });

    const query = requestsTo(fetchMock, LIST_PATH)[0]?.searchParams;

    expect(query?.get("order")).toBe("desc");
    expect(query?.get("page_size")).toBe("20");
    expect(query?.has("next_token")).toBe(false);
  });

  it("asks for the next page with the token of the previous one", async () => {
    const second = item({ material_id: OTHER_ID, reread_id: OTHER_ID, title: "Dead Souls" });
    const fetchMock = renderPage({
      [LIST_PATH]: (request) =>
        new URL(request.url).searchParams.get("next_token") === "page-2"
          ? { body: { items: [second], total_count: 2, next_token: null } }
          : { body: { items: [item()], total_count: 2, next_token: "page-2" } },
    });
    await screen.findByRole("heading", { name: "War and Peace" });

    fireEvent.click(screen.getAllByRole("button", { name: "Next »" })[0]!);

    expect(await screen.findByRole("heading", { name: "Dead Souls" })).toBeTruthy();
    expect(requestsTo(fetchMock, LIST_PATH)).toHaveLength(2);
  });

  it("opens the reading log form of the material from the menu", async () => {
    renderPage({ [LIST_PATH]: { body: page() } });

    fireEvent.click(await screen.findByRole("button", { name: "Actions" }));
    fireEvent.click(screen.getByRole("menuitem", { name: "Add reading log" }));

    expect(
      await screen.findByText("Add reading log page, back to /materials/rereading"),
    ).toBeTruthy();
  });

  it("offers the same menu as a material being read", async () => {
    renderPage({ [LIST_PATH]: { body: page() } });

    fireEvent.click(await screen.findByRole("button", { name: "Actions" }));

    expect(screen.getAllByRole("menuitem").map((menuItem) => menuItem.textContent)).toEqual([
      "Edit",
      "Open notes",
      "Open reading log",
      "Add note",
      "Add reading log",
    ]);
  });

  it("names the dialog and the material it completes", async () => {
    renderPage({ [LIST_PATH]: { body: page() } });

    await openComplete();

    const dialog = document.querySelector("dialog");
    const titleId = dialog?.getAttribute("aria-labelledby") ?? "";
    expect(document.getElementById(titleId)?.textContent).toBe("Reread completion date");
    expect(dialog?.textContent).toContain("War and Peace");
  });

  it("keeps the way back from a page that became empty", async () => {
    renderPage({
      [LIST_PATH]: (request) =>
        new URL(request.url).searchParams.get("next_token") === "page-2"
          ? { body: { items: [], total_count: 1, next_token: null } }
          : { body: { items: [item()], total_count: 1, next_token: "page-2" } },
    });
    await screen.findByRole("heading", { name: "War and Peace" });

    fireEvent.click(screen.getAllByRole("button", { name: "Next »" })[0]!);

    expect(await screen.findByText("No rereading materials found")).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: "« Prev" }));
    expect(await screen.findByRole("heading", { name: "War and Peace" })).toBeTruthy();
  });

  it("does not call the end of a reread with records a removal", async () => {
    renderPage({ [LIST_PATH]: { body: page() } });

    await openComplete();

    expect(showModal).toHaveBeenCalledTimes(1);
    expect(screen.queryByRole("button", { name: "Cancel reread" })).toBeNull();
    expect(document.querySelector("dialog")?.textContent).not.toContain("removed");
  });

  it("offers to cancel a reread without records instead of completing it", async () => {
    renderPage({ [LIST_PATH]: { body: page([item({ pages_read: 0, percent_read: 0 })]) } });

    await openCancel();

    const dialog = document.querySelector("dialog");
    const titleId = dialog?.getAttribute("aria-labelledby") ?? "";
    expect(screen.queryByRole("button", { name: "Complete" })).toBeNull();
    expect(document.getElementById(titleId)?.textContent).toBe("Cancel the reread");
    expect(dialog?.textContent).toContain("War and Peace");
    expect(dialog?.textContent).toContain("The reread has no reading log records: it is removed.");
    expect(dialogButton("Keep the reread")).toBeTruthy();
  });

  it("cancels a reread without records and reloads the list", async () => {
    vi.useFakeTimers({ toFake: ["Date"], now: new Date(TODAY) });
    const fetchMock = renderPage({
      [LIST_PATH]: { body: page([item({ pages_read: 0, percent_read: 0 })]) },
      [COMPLETE]: DELETED,
    });
    await openCancel();

    fireEvent.click(dialogButton("Cancel reread"));

    await waitFor(() => expect(close).toHaveBeenCalledTimes(1));
    expect(await completeRequest(fetchMock)?.json()).toEqual({ completed_at: "2026-03-15" });
    await waitFor(() => expect(requestsTo(fetchMock, LIST_PATH)).toHaveLength(2));
  });

  it("takes a completion that came back without a reply as a failure", async () => {
    renderPage({ [LIST_PATH]: { body: page() }, [COMPLETE]: { status: 204 } });
    await openComplete();

    fireEvent.click(dialogButton("Complete"));

    expect((await screen.findByText("Empty response body")).closest("dialog")).not.toBeNull();
    expect(close).not.toHaveBeenCalled();
  });

  it("completes the reread today unless another date is chosen", async () => {
    vi.useFakeTimers({ toFake: ["Date"], now: new Date(TODAY) });
    const fetchMock = renderPage({ [LIST_PATH]: { body: page() }, [COMPLETE]: COMPLETED });
    await openComplete();
    expect(completionDate().value).toBe("2026-03-15");

    fireEvent.click(dialogButton("Complete"));

    await waitFor(() => expect(close).toHaveBeenCalledTimes(1));
    expect(await completeRequest(fetchMock)?.json()).toEqual({ completed_at: "2026-03-15" });
  });

  it("completes the reread on the chosen date and reloads the list", async () => {
    const fetchMock = renderPage({ [LIST_PATH]: { body: page() }, [COMPLETE]: COMPLETED });
    await openComplete();

    fireEvent.change(completionDate(), { target: { value: "2026-03-10" } });
    fireEvent.click(dialogButton("Complete"));

    await waitFor(() => expect(requestsTo(fetchMock, LIST_PATH)).toHaveLength(2));
    expect(await completeRequest(fetchMock)?.json()).toEqual({ completed_at: "2026-03-10" });
  });

  it.each([
    { status: 400, detail: "The reread ends before its last record" },
    { status: 400, detail: NOT_READ_TO_THE_END },
    { status: 409, detail: "The material is not being reread" },
  ])("says why the completion was refused with $status", async ({ status, detail }) => {
    renderPage({ [LIST_PATH]: { body: page() }, [COMPLETE]: { status, body: { detail } } });
    await openComplete();

    fireEvent.click(dialogButton("Complete"));

    expect((await screen.findByText(detail)).closest("dialog")).not.toBeNull();
    expect(close).not.toHaveBeenCalled();
  });

  it("does not take a second completion while the first one is being saved", async () => {
    renderPage({
      [LIST_PATH]: { body: page() },
      [COMPLETE]: () => new Promise<Reply>(() => undefined),
    });
    await openComplete();
    const confirm = dialogButton("Complete");

    fireEvent.click(confirm);

    await waitFor(() => expect(confirm.disabled).toBe(true));
  });

  it("points an empty list at the completed materials", async () => {
    renderPage({ [LIST_PATH]: { body: page([]) } });

    expect(await screen.findByText("No rereading materials found")).toBeTruthy();
    const link = screen.getByRole("link", { name: "Pick a completed one to go through again" });
    expect(link.getAttribute("href")).toBe("/materials/completed");
  });

  it("shows why the list did not load", async () => {
    renderPage({ [LIST_PATH]: { status: 500, body: { detail: "Database error" } } });

    expect((await screen.findByRole("alert")).textContent).toBe("Database error");
  });
});
