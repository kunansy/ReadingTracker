// @vitest-environment jsdom
import { cleanup, fireEvent, screen, waitFor } from "@testing-library/react";
import type { ReactElement } from "react";
import { useLocation } from "react-router-dom";
import { afterEach, describe, expect, it, vi } from "vitest";

import { renderPage, stubGetRoutes } from "../test/tagInput";
import { ListCardsPage } from "./cards/ListCardsPage";
import { ListReadingLogsPage } from "./reading_log/ListReadingLogsPage";

vi.mock("../api/client", async (importOriginal) => {
  const actual = await importOriginal<typeof import("../api/client")>();
  const { default: createClient } = await import("openapi-fetch");
  return {
    ...actual,
    api: createClient<import("../api/schema").paths>({
      baseUrl: "http://localhost",
      fetch: (request) => globalThis.fetch(request),
    }),
  };
});

const MATERIAL_ID = "11111111-1111-1111-1111-111111111111";
const EMPTY_PAGE = { items: [], next_token: null, total_count: 0 };
const TITLES = { items: { [MATERIAL_ID]: "Dune" } };

class NoopResizeObserver {
  observe(): void {}
  unobserve(): void {}
  disconnect(): void {}
}

function stubApi(routes: Readonly<Record<string, unknown>>): void {
  stubGetRoutes(routes);
  vi.stubGlobal("ResizeObserver", NoopResizeObserver);
}

function LocationProbe() {
  const location = useLocation();
  return <output data-testid="search">{location.search}</output>;
}

function renderWithProbe(page: ReactElement, url: string): void {
  renderPage(
    <>
      {page}
      <LocationProbe />
    </>,
    url,
  );
}

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

describe.each([
  {
    name: "cards",
    page: <ListCardsPage />,
    routes: { "/api/v1/cards/": EMPTY_PAGE, "/api/v1/materials/with-cards-titles": TITLES },
  },
  {
    name: "reading logs",
    page: <ListReadingLogsPage />,
    routes: { "/api/v1/reading_logs/": EMPTY_PAGE, "/api/v1/materials/read-titles": TITLES },
  },
])("material filter on the $name page", ({ page, routes }) => {
  it("keeps the chosen material when Search is pressed", async () => {
    stubApi(routes);
    renderWithProbe(page, `/?material_id=${MATERIAL_ID}`);
    await screen.findByDisplayValue("Dune");

    fireEvent.click(screen.getByRole("button", { name: "Search" }));

    expect(screen.getByTestId("search").textContent).toBe(`?material_id=${MATERIAL_ID}`);
  });

  it("gives the material the native clear button of a search input", async () => {
    stubApi(routes);
    renderWithProbe(page, `/?material_id=${MATERIAL_ID}`);

    expect((await screen.findByDisplayValue<HTMLInputElement>("Dune")).type).toBe("search");
  });

  it("drops the filter when the material is erased", async () => {
    stubApi(routes);
    renderWithProbe(page, `/?material_id=${MATERIAL_ID}`);
    const input = await screen.findByDisplayValue("Dune");

    fireEvent.change(input, { target: { value: "" } });

    await waitFor(() => expect(screen.getByTestId("search").textContent).toBe(""));
  });
});

describe("reading logs page", () => {
  it("says so when there are no logs", async () => {
    stubApi({ "/api/v1/reading_logs/": EMPTY_PAGE, "/api/v1/materials/read-titles": TITLES });
    renderPage(<ListReadingLogsPage />, "/");

    expect(await screen.findByText("No reading logs found")).toBeTruthy();
  });
});
