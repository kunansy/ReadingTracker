// @vitest-environment jsdom
import { act, cleanup, fireEvent, screen, waitFor } from "@testing-library/react";
import { Route, Routes } from "react-router-dom";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import type { CompletedItem, MaterialStatistics } from "../../api/schema";
import { ContextMenuProvider } from "../../contexts/ContextMenuContext";
import { materialKeys } from "../../materials/queries";
import { renderAt, requestsTo, stubApi, type Reply } from "../../test/api";
import { AWARD_PATH, toastLines, withToaster } from "../../test/toaster";
import { factValues } from "../../test/facts";
import { CompletedMaterialPage } from "./CompletedMaterialPage";

vi.mock("../../api/client", async (importOriginal) => {
  const { withAbsoluteApi } = await import("../../test/apiClient");
  return withAbsoluteApi(importOriginal<typeof import("../../api/client")>);
});

const MATERIAL_ID = "11111111-1111-4111-8111-111111111111";

const MATERIAL: CompletedItem = {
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
  completed_at: "2026-02-10T00:00:00Z",
  sort_key: "2026-01-01T00:00:00.000000$$1",
};

const STATISTICS: MaterialStatistics = {
  material: MATERIAL,
  started_at: "2026-01-02",
  completed_at: "2026-02-10",
  duration: 40,
  lost_time: 5,
  total: 1200,
  mean: 30,
  notes_count: 12,
  remaining_pages: null,
  remaining_days: null,
  total_reading_duration: "1 months, 10 days",
  would_be_completed: null,
  percent_completed: 100,
  rereads_count: 0,
};
const TITLES_PATH = "/api/v1/materials/rereading-titles";
const REREADS_PATH = `/api/v1/materials/${MATERIAL_ID}/rereads`;
const TODAY = "2026-03-15T12:00:00";

type Route = Parameters<typeof stubApi>[0][string];

const never = () => new Promise<Reply>(() => undefined);

interface Replies {
  material?: Route;
  analytics?: Route;
  outline?: Route;
  reread?: Route;
  rereadingTitles?: Route;
}

const COMPLETED_ROUTE = (
  <Route path="/materials/completed/:materialId" element={withToaster(<CompletedMaterialPage />)} />
);

const PAGE = (
  <ContextMenuProvider>
    <Routes>
      {COMPLETED_ROUTE}
      <Route path="/materials/rereading" element={<p>Rereading page</p>} />
    </Routes>
  </ContextMenuProvider>
);

/** The page stays mounted wherever a started reread leads. */
const PINNED_PAGE = (
  <ContextMenuProvider>
    <Routes location={`/materials/completed/${MATERIAL_ID}`}>{COMPLETED_ROUTE}</Routes>
  </ContextMenuProvider>
);

function stubPage({
  materialId = MATERIAL_ID,
  material = { body: { material: MATERIAL } },
  analytics = { body: { statistics: STATISTICS } },
  outline = { status: 204 },
  reread = { status: 201, body: { reread_id: "22222222-2222-4222-8222-222222222222" } },
  rereadingTitles = { body: { items: {} } },
}: Replies & { materialId?: string } = {}) {
  return stubApi({
    [`/api/v1/materials/${materialId}`]: material,
    [`/api/v1/materials/${materialId}/analytics`]: analytics,
    [`POST /api/v1/materials/${materialId}/outline`]: outline,
    [`POST /api/v1/materials/${materialId}/rereads`]: reread,
    [TITLES_PATH]: rereadingTitles,
  });
}

function renderPage(options: Parameters<typeof stubPage>[0] = {}) {
  const fetchMock = stubPage(options);
  renderAt(PAGE, `/materials/completed/${options.materialId ?? MATERIAL_ID}`);
  return fetchMock;
}

const showModal = vi.fn();

beforeEach(() => {
  showModal.mockClear();
  HTMLDialogElement.prototype.showModal = showModal;
  HTMLDialogElement.prototype.close = vi.fn();
});

afterEach(() => {
  cleanup();
  vi.useRealTimers();
  vi.unstubAllGlobals();
  vi.unstubAllEnvs();
});

async function openMenu(): Promise<void> {
  fireEvent.click(await screen.findByRole("button", { name: "Actions" }));
}

async function openRereadDialog(label = "Re-read") {
  await screen.findByRole("button", { name: "Actions" });
  // The item appears once the rereading titles have loaded.
  await waitFor(async () => {
    await openMenu();
    expect(screen.getByRole("menuitem", { name: label })).toBeTruthy();
  });
  fireEvent.click(screen.getByRole("menuitem", { name: label }));
}

function rereadDialog(): HTMLDialogElement {
  const dialog = document.querySelector("dialog");
  if (!dialog) {
    throw new Error("dialog not found");
  }
  return dialog;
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

function rereadDate(): HTMLInputElement {
  const input = document.querySelector<HTMLInputElement>("dialog input[type=date]");
  if (!input) {
    throw new Error("date input not found");
  }
  return input;
}

describe("CompletedMaterialPage", () => {
  it("shows the material and how it was read", async () => {
    renderPage();

    expect(await screen.findByRole("heading", { name: "War and Peace" })).toBeTruthy();
    expect(screen.getByText("Tolstoy")).toBeTruthy();
    expect(screen.getAllByRole("listitem").map((tag) => tag.textContent)).toEqual([
      "classic",
      "novel",
    ]);
    expect(factValues("Completed")).toEqual(["2026-02-10"]);
    await screen.findByText("Total duration");
    expect(factValues("Total duration")).toEqual(["1 months, 10 days"]);
    expect(factValues("Notes")).toEqual(["12"]);
    expect(screen.getByRole("button", { name: "Outline" })).toBeTruthy();
  });

  it("shows the same days west of UTC", async () => {
    vi.stubEnv("TZ", "America/New_York");
    renderPage();

    await screen.findByText("Started");

    expect(factValues("Started")).toEqual(["2026-01-02"]);
    expect(factValues("Completed")).toEqual(["2026-02-10"]);
  });

  it("shows the material without waiting for its analytics", async () => {
    renderPage({ analytics: never });

    expect(await screen.findByRole("heading", { name: "War and Peace" })).toBeTruthy();
    expect(screen.getByText("Loading the analytics…")).toBeTruthy();
  });

  it("asks for the analytics without waiting for the material", async () => {
    const fetchMock = renderPage({ material: never });

    await waitFor(() =>
      expect(requestsTo(fetchMock, `/api/v1/materials/${MATERIAL_ID}/analytics`)).toHaveLength(1),
    );
  });

  it("keeps the material when its analytics fail", async () => {
    renderPage({ analytics: { status: 500, body: { detail: "Database error" } } });

    expect(await screen.findByText("Could not load the analytics: Database error")).toBeTruthy();
    expect(screen.getByRole("heading", { name: "War and Peace" })).toBeTruthy();
  });

  it("reports the outline and stores what it has earned", async () => {
    const fetchMock = renderPage();

    fireEvent.click(await screen.findByRole("button", { name: "Outline" }));

    await waitFor(() => expect(requestsTo(fetchMock, AWARD_PATH)).toHaveLength(1));
    expect(toastLines()).toEqual(["Outline done."]);
  });

  it("reminds of the outline of a material with notes", async () => {
    renderPage();

    expect(await screen.findByText("12 notes written: the outline is one step away.")).toBeTruthy();
  });

  it("does not take a second outline while the first one is being saved", async () => {
    renderPage({ outline: never });
    const button = await screen.findByRole<HTMLButtonElement>("button", { name: "Outline" });
    expect(button.disabled).toBe(false);

    fireEvent.click(button);

    await waitFor(() => expect(button.disabled).toBe(true));
  });

  it("says why the outline failed and keeps the material", async () => {
    renderPage({ outline: { status: 500, body: { detail: "Database error" } } });

    fireEvent.click(await screen.findByRole("button", { name: "Outline" }));

    const alert = await screen.findByRole("alert");
    expect(alert.textContent).toBe("Outline failed: Database error");
    expect(screen.getByRole("heading", { name: "War and Peace" })).toBeTruthy();
  });

  it("does not offer to outline an outlined material", async () => {
    renderPage({ material: { body: { material: { ...MATERIAL, is_outlined: true } } } });

    expect(await screen.findByText("Outlined")).toBeTruthy();
    expect(screen.queryByRole("button", { name: "Outline" })).toBeNull();
  });

  it.each([
    { materialType: "book", label: "Re-read" },
    { materialType: "article", label: "Re-read" },
    { materialType: "lecture", label: "Re-watch" },
    { materialType: "course", label: "Re-watch" },
    { materialType: "audiobook", label: "Re-listen" },
  ] as const)("offers to $label a $materialType", async ({ materialType, label }) => {
    renderPage({
      material: { body: { material: { ...MATERIAL, material_type: materialType } } },
    });

    await openRereadDialog(label);

    expect(showModal).toHaveBeenCalledTimes(1);
    expect(dialogButton(label)).toBeTruthy();
  });

  it("starts a reread today unless another date is chosen", async () => {
    vi.useFakeTimers({ toFake: ["Date"], now: new Date(TODAY) });
    const fetchMock = renderPage();
    await openRereadDialog();
    expect(rereadDate().value).toBe("2026-03-15");

    fireEvent.click(dialogButton("Re-read"));

    expect(await screen.findByText("Rereading page")).toBeTruthy();
    const request = fetchMock.mock.calls
      .map(([sent]) => sent)
      .find((sent) => sent.method === "POST" && new URL(sent.url).pathname === REREADS_PATH);
    expect(await request?.json()).toEqual({ started_at: "2026-03-15" });
  });

  it("starts a reread on the chosen date", async () => {
    const fetchMock = renderPage();
    await openRereadDialog();

    fireEvent.change(rereadDate(), { target: { value: "2026-03-01" } });
    fireEvent.click(dialogButton("Re-read"));

    await screen.findByText("Rereading page");
    const request = fetchMock.mock.calls
      .map(([sent]) => sent)
      .find((sent) => sent.method === "POST" && new URL(sent.url).pathname === REREADS_PATH);
    expect(await request?.json()).toEqual({ started_at: "2026-03-01" });
  });

  it.each([
    { status: 400, detail: "Material already has an open reread" },
    { status: 400, detail: "Start date must not be before the material completion" },
    { status: 409, detail: "AlreadyExistsError: The record already exists" },
  ])("says why the reread was refused with $status", async ({ status, detail }) => {
    renderPage({ reread: { status, body: { detail } } });
    await openRereadDialog();

    fireEvent.click(dialogButton("Re-read"));

    expect((await screen.findByText(detail)).closest("dialog")).not.toBeNull();
    expect(screen.queryByText("Rereading page")).toBeNull();
  });

  it("opens the reread of a material being reread instead of starting one", async () => {
    renderPage({ rereadingTitles: { body: { items: { [MATERIAL_ID]: MATERIAL.title } } } });
    await screen.findByRole("heading", { name: MATERIAL.title });
    await waitFor(() => {
      fireEvent.click(screen.getByRole("button", { name: "Actions" }));
      expect(screen.getByRole("menuitem", { name: "Open the reread" })).toBeTruthy();
    });
    expect(screen.queryByRole("menuitem", { name: "Re-read" })).toBeNull();

    fireEvent.click(screen.getByRole("menuitem", { name: "Open the reread" }));

    expect(await screen.findByText("Rereading page")).toBeTruthy();
    expect(showModal).not.toHaveBeenCalled();
  });

  it("does not offer the reread before the rereading titles load", async () => {
    renderPage({ rereadingTitles: never });
    await screen.findByRole("heading", { name: MATERIAL.title });

    await openMenu();

    expect(screen.getByRole("menuitem", { name: "Edit" })).toBeTruthy();
    expect(screen.queryByRole("menuitem", { name: "Re-read" })).toBeNull();
    expect(screen.queryByRole("menuitem", { name: "Open the reread" })).toBeNull();
  });

  it("does not offer the reread when the rereading titles did not load", async () => {
    renderPage({ rereadingTitles: { status: 500, body: { detail: "Database error" } } });
    await screen.findByRole("heading", { name: MATERIAL.title });

    expect((await screen.findByRole("alert")).textContent).toBe(
      "Could not load the rereads: Database error",
    );
    await openMenu();

    expect(screen.getByRole("menuitem", { name: "Edit" })).toBeTruthy();
    expect(screen.queryByRole("menuitem", { name: "Re-read" })).toBeNull();
    expect(screen.queryByRole("menuitem", { name: "Open the reread" })).toBeNull();
  });

  it("keeps offering the reread when the rereading titles fail to refresh", async () => {
    const replies: Reply[] = [{ body: { items: {} } }];
    stubPage({
      rereadingTitles: () => replies.shift() ?? { status: 500, body: { detail: "Database error" } },
    });
    const queryClient = renderAt(PAGE, `/materials/completed/${MATERIAL_ID}`);
    await screen.findByRole("heading", { name: MATERIAL.title });
    await waitFor(() =>
      expect(queryClient.getQueryState(materialKeys.rereadingTitles)?.status).toBe("success"),
    );

    await act(() => queryClient.invalidateQueries({ queryKey: materialKeys.rereadingTitles }));

    expect(queryClient.getQueryState(materialKeys.rereadingTitles)?.status).toBe("error");
    expect(screen.queryByRole("alert")).toBeNull();
    await openMenu();
    expect(screen.getByRole("menuitem", { name: "Re-read" })).toBeTruthy();
  });

  it("offers to open the reread once it has started", async () => {
    const titles: Record<string, string> = {};
    const fetchMock = stubPage({
      reread: () => {
        titles[MATERIAL_ID] = MATERIAL.title;
        return { status: 201, body: { reread_id: "22222222-2222-4222-8222-222222222222" } };
      },
      rereadingTitles: () => ({ body: { items: titles } }),
    });
    renderAt(PINNED_PAGE, `/materials/completed/${MATERIAL_ID}`);
    await openRereadDialog();
    expect(requestsTo(fetchMock, TITLES_PATH)).toHaveLength(1);

    fireEvent.click(dialogButton("Re-read"));

    await waitFor(() => expect(requestsTo(fetchMock, TITLES_PATH)).toHaveLength(2));
    await waitFor(async () => {
      await openMenu();
      expect(screen.getByRole("menuitem", { name: "Open the reread" })).toBeTruthy();
    });
    expect(screen.queryByRole("menuitem", { name: "Re-read" })).toBeNull();
  });

  it("asks for nothing again after a refused reread", async () => {
    const detail = "Material already has an open reread";
    const fetchMock = renderPage({ reread: { status: 400, body: { detail } } });
    await screen.findByText("Total duration");
    await openRereadDialog();
    fetchMock.mockClear();

    fireEvent.click(dialogButton("Re-read"));
    await screen.findByText(detail);

    expect(fetchMock.mock.calls.map(([sent]) => new URL(sent.url).pathname)).toEqual([
      REREADS_PATH,
    ]);
  });

  it("opens the reread when the dialog is closed before the server answers", async () => {
    let answer: (reply: Reply) => void = () => undefined;
    const pending = new Promise<Reply>((resolve) => {
      answer = resolve;
    });
    const fetchMock = renderPage({ reread: () => pending });
    await openRereadDialog();
    fireEvent.click(dialogButton("Re-read"));
    await waitFor(() => expect(requestsTo(fetchMock, REREADS_PATH)).toHaveLength(1));

    fireEvent(rereadDialog(), new Event("close"));
    answer({ status: 201, body: { reread_id: "22222222-2222-4222-8222-222222222222" } });

    expect(await screen.findByText("Rereading page")).toBeTruthy();
  });

  it("returns to the menu button when the dialog is closed", async () => {
    renderPage();
    await openRereadDialog();

    fireEvent(rereadDialog(), new Event("close"));

    expect(document.activeElement).toBe(screen.getByRole("button", { name: "Actions" }));
  });

  it("does not take a second reread while the first one is being saved", async () => {
    renderPage({ reread: never });
    await openRereadDialog();
    const confirm = dialogButton("Re-read");

    fireEvent.click(confirm);

    await waitFor(() => expect(confirm.disabled).toBe(true));
  });

  it.each([
    { materialType: "book", count: 1, label: "Re-read", value: "1 time" },
    { materialType: "lecture", count: 2, label: "Re-watched", value: "2 times" },
    { materialType: "audiobook", count: 3, label: "Re-listened", value: "3 times" },
  ] as const)(
    "says a $materialType was gone through again $value",
    async ({ materialType, count, label, value }) => {
      const material = { ...MATERIAL, material_type: materialType };
      renderPage({
        material: { body: { material } },
        analytics: { body: { statistics: { ...STATISTICS, material, rereads_count: count } } },
      });

      await screen.findByText("Total duration");

      expect(factValues(label)).toEqual([value]);
    },
  );

  it("says nothing about rereads of a material read once", async () => {
    renderPage();

    await screen.findByText("Total duration");

    expect(factValues("Re-read")).toEqual([]);
  });

  it("says the material is not found on 404", async () => {
    renderPage({ material: { status: 404, body: { detail: "Material not found" } } });

    expect(await screen.findByText("No completed material found")).toBeTruthy();
  });

  it.each([
    { state: "queued", dates: { started_at: null, completed_at: null } },
    { state: "being read", dates: { completed_at: null } },
  ])("does not show a material that is $state", async ({ dates }) => {
    renderPage({ material: { body: { material: { ...MATERIAL, ...dates } } } });

    expect(await screen.findByText("No completed material found")).toBeTruthy();
    expect(screen.queryByRole("heading", { name: "War and Peace" })).toBeNull();
  });

  it("does not call a material missing while its state is being refreshed", async () => {
    const reading = { ...MATERIAL, completed_at: null };
    const replies: (() => Reply | Promise<Reply>)[] = [
      () => ({ body: { material: reading } }),
      never,
    ];
    stubApi({
      [`/api/v1/materials/${MATERIAL_ID}`]: () => (replies.shift() ?? never)(),
      [`/api/v1/materials/${MATERIAL_ID}/analytics`]: { body: { statistics: STATISTICS } },
    });
    const queryClient = renderAt(PAGE, `/materials/completed/${MATERIAL_ID}`);
    await screen.findByText("No completed material found");

    void queryClient.invalidateQueries({ queryKey: materialKeys.byId(MATERIAL_ID) });

    expect(await screen.findByText("Loading…")).toBeTruthy();
    expect(screen.queryByText("No completed material found")).toBeNull();
  });

  it("shows another failure as an error", async () => {
    renderPage({ material: { status: 500, body: { detail: "Database error" } } });

    expect(await screen.findByText("Database error")).toBeTruthy();
    expect(screen.queryByText("No completed material found")).toBeNull();
  });

  it("refuses an id that is not a UUID without asking the server", () => {
    const fetchMock = renderPage({ materialId: "not-a-uuid" });

    expect(screen.getByText("Invalid material id")).toBeTruthy();
    expect(fetchMock).not.toHaveBeenCalled();
  });
});
