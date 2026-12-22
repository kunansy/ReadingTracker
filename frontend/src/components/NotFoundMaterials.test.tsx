// @vitest-environment jsdom
import { cleanup, render, screen } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { afterEach, describe, expect, test } from "vitest";

import { NotFoundMaterials } from "./NotFoundMaterials";

afterEach(cleanup);

describe("NotFoundMaterials", () => {
  test("names what is missing", () => {
    render(<NotFoundMaterials kind="materials" />, { wrapper: MemoryRouter });

    expect(screen.getByText("No materials found")).toBeTruthy();
    expect(screen.queryByRole("link")).toBeNull();
  });

  test("links to where the missing items come from", () => {
    render(
      <NotFoundMaterials
        kind="materials"
        action={{ text: "Add a material", to: "/materials/add" }}
      />,
      { wrapper: MemoryRouter },
    );

    expect(screen.getByRole("link", { name: "Add a material" }).getAttribute("href")).toBe(
      "/materials/add",
    );
  });
});
