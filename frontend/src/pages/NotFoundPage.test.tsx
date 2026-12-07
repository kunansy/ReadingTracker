// @vitest-environment jsdom
import { cleanup, render, screen } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { afterEach, expect, test } from "vitest";

import { NotFoundPage } from "./NotFoundPage";

afterEach(cleanup);

test("says the page is missing and links back to the materials", () => {
  render(
    <MemoryRouter>
      <NotFoundPage />
    </MemoryRouter>,
  );

  expect(screen.getByRole("heading", { name: "Page not found" })).toBeTruthy();
  expect(screen.getByRole("link", { name: "Go to materials" }).getAttribute("href")).toBe(
    "/materials",
  );
});
