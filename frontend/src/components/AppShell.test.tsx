// @vitest-environment jsdom
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { Link, MemoryRouter, Route, Routes } from "react-router-dom";
import { afterEach, describe, expect, test } from "vitest";

import { Toaster, ToasterProvider, useToast } from "../motion/Toaster";
import { AppShell } from "./AppShell";

function SavePage() {
  const { showToast } = useToast();
  return (
    <button type="button" onClick={() => showToast({ message: "Log saved" })}>
      Save
    </button>
  );
}

function renderShell() {
  return render(
    <QueryClientProvider client={new QueryClient()}>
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

afterEach(cleanup);

describe("AppShell", () => {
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
});
