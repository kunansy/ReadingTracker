// @vitest-environment jsdom
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { MemoryRouter, Route, Routes } from "react-router-dom";
import { afterEach, describe, expect, test } from "vitest";

import { MobileNav } from "./MobileNav";

function renderNav() {
  return render(
    <QueryClientProvider client={new QueryClient()}>
      <MemoryRouter initialEntries={["/materials"]}>
        <MobileNav />
        <Routes>
          <Route path="/materials" element={<p>materials page</p>} />
          <Route path="/notes" element={<p>notes page</p>} />
        </Routes>
      </MemoryRouter>
    </QueryClientProvider>,
  );
}

afterEach(cleanup);

describe("MobileNav", () => {
  test("is collapsed until the toggle is pressed", () => {
    renderNav();
    const toggle = screen.getByRole("button", { name: "Open menu" });

    expect(toggle.getAttribute("aria-expanded")).toBe("false");

    fireEvent.click(toggle);

    expect(screen.getByRole("button", { name: "Close menu" }).getAttribute("aria-expanded")).toBe(
      "true",
    );
  });

  test("navigates in place and closes when a link is chosen", () => {
    renderNav();
    fireEvent.click(screen.getByRole("button", { name: "Open menu" }));

    fireEvent.click(screen.getByRole("link", { name: "Notes" }));

    expect(screen.getByText("notes page")).toBeTruthy();
    expect(screen.getByRole("button", { name: "Open menu" }).getAttribute("aria-expanded")).toBe(
      "false",
    );
  });

  test("marks the current section", () => {
    renderNav();

    expect(screen.getByRole("link", { name: "Materials" }).getAttribute("aria-current")).toBe(
      "page",
    );
    expect(screen.getByRole("link", { name: "Notes" }).getAttribute("aria-current")).toBeNull();
  });

  test("closes on Escape and returns focus to the toggle", () => {
    renderNav();
    const toggle = screen.getByRole("button", { name: "Open menu" });
    fireEvent.click(toggle);

    fireEvent.keyDown(window, { key: "Escape" });

    expect(toggle.getAttribute("aria-expanded")).toBe("false");
    expect(document.activeElement).toBe(toggle);
  });
});
