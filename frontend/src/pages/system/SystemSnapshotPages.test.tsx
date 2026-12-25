// @vitest-environment jsdom
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import type { ReactNode } from "react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { SystemBackupPage } from "./SystemBackupPage";
import { SystemRestorePage } from "./SystemRestorePage";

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

const COUNTS = {
  materials_count: 1,
  reading_log_count: 2,
  statuses_count: 3,
  notes_count: 4,
  cards_count: 5,
  repeats_count: 6,
  rereads_count: 8,
  note_repeats_history_count: 7,
};

function requestedPaths(fetchMock: ReturnType<typeof vi.fn>): string[] {
  return fetchMock.mock.calls.map(([request]) => new URL((request as Request).url).pathname);
}

function renderPage(page: ReactNode) {
  const queryClient = new QueryClient({ defaultOptions: { mutations: { retry: false } } });
  return render(<QueryClientProvider client={queryClient}>{page}</QueryClientProvider>);
}

describe("system snapshot pages", () => {
  let fetchMock: ReturnType<typeof vi.fn>;

  beforeEach(() => {
    fetchMock = vi.fn(() =>
      Promise.resolve(
        new Response(JSON.stringify(COUNTS), {
          status: 200,
          headers: { "Content-Type": "application/json" },
        }),
      ),
    );
    vi.stubGlobal("fetch", fetchMock);
  });

  afterEach(() => {
    cleanup();
    vi.unstubAllGlobals();
  });

  it("does not restore when the page opens", () => {
    renderPage(<SystemRestorePage />);

    expect(fetchMock).not.toHaveBeenCalled();
  });

  it("does not restore until the confirmation is accepted", () => {
    renderPage(<SystemRestorePage />);

    fireEvent.click(screen.getByRole("button", { name: "Restore from backup" }));

    expect(fetchMock).not.toHaveBeenCalled();
    expect(screen.getByRole("alertdialog")).toBeTruthy();
  });

  it("closes the confirmation without restoring on cancel", () => {
    renderPage(<SystemRestorePage />);
    fireEvent.click(screen.getByRole("button", { name: "Restore from backup" }));

    fireEvent.click(screen.getByRole("button", { name: "Cancel" }));

    expect(fetchMock).not.toHaveBeenCalled();
    expect(screen.queryByRole("alertdialog")).toBeNull();
  });

  it("restores after the confirmation is accepted", async () => {
    renderPage(<SystemRestorePage />);
    fireEvent.click(screen.getByRole("button", { name: "Restore from backup" }));

    fireEvent.click(screen.getByRole("button", { name: "Replace the database" }));

    expect(await screen.findByText(/Restore was completed successfully/)).toBeTruthy();
    expect(requestedPaths(fetchMock)).toEqual(["/api/v1/system/restore"]);
  });

  it("does not back up when the page opens", () => {
    renderPage(<SystemBackupPage />);

    expect(fetchMock).not.toHaveBeenCalled();
  });

  it("backs up on the button", async () => {
    renderPage(<SystemBackupPage />);

    fireEvent.click(screen.getByRole("button", { name: "Create a backup" }));

    const message = await screen.findByText(/Backup was created successfully/);
    expect(message.textContent).toContain("6 repeats, 8 rereads, 7 note repeats");
    expect(requestedPaths(fetchMock)).toEqual(["/api/v1/system/backup"]);
  });

  it("shows why the backup failed", async () => {
    fetchMock.mockResolvedValueOnce(
      new Response(JSON.stringify({ detail: "storage is down" }), {
        status: 503,
        headers: { "Content-Type": "application/json" },
      }),
    );
    renderPage(<SystemBackupPage />);

    fireEvent.click(screen.getByRole("button", { name: "Create a backup" }));

    expect((await screen.findByRole("alert")).textContent).toContain("storage is down");
  });
});
