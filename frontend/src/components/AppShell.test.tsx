// @vitest-environment jsdom
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { Link, MemoryRouter, Route, Routes } from "react-router-dom";
import { afterEach, describe, expect, test, vi } from "vitest";

import { overview } from "../motivation/testData";
import { Toaster, ToasterProvider, useToast } from "../motion/Toaster";
import { systemKeys } from "../system/queries";
import { stubApi } from "../test/api";
import { focusMain } from "../utils/focusMain";
import { AppShell } from "./AppShell";

function SavePage() {
  const { showToast } = useToast();
  return (
    <button type="button" onClick={() => showToast({ message: "Log saved" })}>
      Save
    </button>
  );
}

function renderShell(queryClient = new QueryClient()) {
  return render(
    <QueryClientProvider client={queryClient}>
      <ToasterProvider>
        <MemoryRouter initialEntries={["/notes"]}>
          <Routes>
            <Route path="/notes" element={<AppShell subnav={<Link to="/notes/add">Add</Link>} />}>
              <Route index element={<SavePage />} />
              <Route path="add" element={<p>add page</p>} />
            </Route>
          </Routes>
          <Toaster />
        </MemoryRouter>
      </ToasterProvider>
    </QueryClientProvider>,
  );
}

afterEach(() => {
  cleanup();
  vi.restoreAllMocks();
  vi.unstubAllGlobals();
});

describe("AppShell", () => {
  test("lets a page move the focus to the main region, which stays out of the tab order", () => {
    renderShell();
    const main = screen.getByRole("main");

    focusMain();

    expect(main.getAttribute("tabindex")).toBe("-1");
    expect(document.activeElement).toBe(main);
  });

  test("restarts the entrance of the main region when the path changes", async () => {
    renderShell();
    const main = screen.getByRole("main");
    expect(main.getAttribute("data-page-enter")).toBe("a");

    fireEvent.click(screen.getByRole("link", { name: "Add" }));

    expect(await screen.findByText("add page")).toBeTruthy();
    expect(screen.getByRole("main")).toBe(main);
    expect(main.getAttribute("data-page-enter")).toBe("b");
  });

  test("shows a toast raised by a page and keeps it across a navigation", async () => {
    renderShell();
    const region = document.querySelector(".toaster");
    expect(region?.getAttribute("role")).toBe("status");

    fireEvent.click(screen.getByRole("button", { name: "Save" }));
    fireEvent.click(screen.getByRole("link", { name: "Add" }));

    expect(await screen.findByText("add page")).toBeTruthy();
    expect(region?.textContent).toContain("Log saved");
  });

  test("a strip that fails to render leaves the page and the navigation", async () => {
    vi.spyOn(console, "error").mockImplementation(() => undefined);
    stubApi({});
    const queryClient = new QueryClient();
    // The overview of a server older than this build.
    const { repeat_streak: _, ...older } = overview();
    queryClient.setQueryData(systemKeys.overview, older);

    renderShell(queryClient);

    expect(screen.getByRole("complementary", { name: "Today" }).textContent).toBe(
      "Today's numbers could not be loaded.",
    );
    expect(screen.getByRole("button", { name: "Save" })).toBeTruthy();
    fireEvent.click(screen.getByRole("link", { name: "Add" }));
    expect(await screen.findByText("add page")).toBeTruthy();
  });
});
