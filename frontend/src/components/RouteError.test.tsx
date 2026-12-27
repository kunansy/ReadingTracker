import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { createMemoryRouter, RouterProvider } from "react-router-dom";
import { afterEach, expect, test, vi } from "vitest";

import { RouteError } from "./RouteError";

function Broken(): never {
  throw new Error("render failed");
}

afterEach(() => {
  cleanup();
  vi.restoreAllMocks();
});

test("names the failure and reloads the application on retry", () => {
  vi.spyOn(console, "error").mockImplementation(() => undefined);
  const reload = vi.fn();
  const router = createMemoryRouter([
    {
      errorElement: <RouteError reload={reload} />,
      children: [{ path: "/", element: <Broken /> }],
    },
  ]);

  render(<RouterProvider router={router} />);

  expect(screen.getByRole("alert").textContent).toContain("render failed");
  fireEvent.click(screen.getByRole("button", { name: "Try again" }));
  expect(reload).toHaveBeenCalledTimes(1);
});
