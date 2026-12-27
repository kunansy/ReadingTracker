// @vitest-environment jsdom
import { QueryClientProvider } from "@tanstack/react-query";
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import {
  FULL_TAGS,
  addTags,
  expectNoTagIsCreatedOnceFull,
  expectTagInputIsSanitized,
  json,
  renderPage,
  stubGetRoutes,
} from "../../test/tagInput";
import { createQueryClient } from "../../auth/queryClient";
import { materialKeys } from "../../materials/queries";
import { overview } from "../../motivation/testData";
import { systemKeys } from "../../system/queries";
import { AWARD_PATH, toastLines, withToaster } from "../../test/toaster";
import { AddMaterialPage } from "./AddMaterialPage";
import { unlabelledFields } from "../../test/labels";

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

beforeEach(() => {
  stubGetRoutes({
    "/api/v1/materials/tags": { tags: [] },
    "/api/v1/materials/authors": { authors: [] },
  });
});

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

describe("AddMaterialPage tags", () => {
  it("sanitizes the typed tag and says so", async () => {
    renderPage(<AddMaterialPage />, "/materials/add");

    await expectTagInputIsSanitized();
  });

  it("does not create a tag past the maximum", async () => {
    renderPage(<AddMaterialPage />, "/materials/add");

    await addTags(FULL_TAGS);

    await expectNoTagIsCreatedOnceFull();
  });
});

describe("AddMaterialPage", () => {
  function stubAdded(status = 201, reply: unknown = {}) {
    const fetchMock = vi.fn((request: Request) => {
      const path = new URL(request.url).pathname;
      if (request.method === "POST" && path === "/api/v1/materials/") {
        return json(status, reply);
      }
      if (path === "/api/v1/materials/tags") {
        return json(200, { tags: [] });
      }
      if (path === "/api/v1/materials/authors") {
        return json(200, { authors: [] });
      }
      return json(404, { detail: `unexpected ${path}` });
    });
    vi.stubGlobal("fetch", fetchMock);
    return fetchMock;
  }

  async function submitMaterial() {
    fireEvent.change(await screen.findByPlaceholderText("Enter a title"), {
      target: { value: "Dune" },
    });
    const materialType = screen.getByPlaceholderText("Enter a material type");
    fireEvent.focus(materialType);
    fireEvent.change(materialType, { target: { value: "book" } });
    fireEvent.keyDown(materialType, { key: "Enter" });
    fireEvent.change(screen.getByPlaceholderText("Enter a count of pages"), {
      target: { value: "600" },
    });
    fireEvent.click(screen.getByRole("button", { name: "Add" }));
  }

  it("reports the material and stores what it has earned", async () => {
    const fetchMock = stubAdded();
    renderPage(withToaster(<AddMaterialPage />), "/materials/add");

    await submitMaterial();

    await waitFor(() => expect(toastLines()).toEqual(["Material added to the queue."]));
    const paths = fetchMock.mock.calls.map(([request]) => new URL(request.url).pathname);
    expect(paths.filter((path) => path === AWARD_PATH)).toHaveLength(1);
  });

  it("shows the id of the stored material and keeps the typed one", async () => {
    const detail = "AlreadyExistsError: Material already exists, id=42";
    stubAdded(409, { detail, existing_id: "42" });
    renderPage(<AddMaterialPage />, "/materials/add");

    await submitMaterial();

    expect((await screen.findByRole("alert")).textContent).toBe(detail);
    expect(screen.getByLabelText<HTMLInputElement>("Title").value).toBe("Dune");
  });

  it("refuses a link that no parser understands without asking the server", async () => {
    const fetchMock = vi.fn((request: Request) =>
      json(200, new URL(request.url).pathname.endsWith("/tags") ? { tags: [] } : { authors: [] }),
    );
    vi.stubGlobal("fetch", fetchMock);
    renderPage(<AddMaterialPage />, "/materials/add");

    fireEvent.change(await screen.findByLabelText("Habr or YouTube URL"), {
      target: { value: "https://example.com/habr" },
    });
    fireEvent.click(screen.getByRole("button", { name: "Parse" }));

    expect((await screen.findByRole("alert")).textContent).toContain(
      "Only Habr and YouTube links can be parsed",
    );
    expect(fetchMock.mock.calls.filter(([request]) => request.method === "POST")).toEqual([]);
  });

  it("keeps the numbers of the day fresh when a link is parsed", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn((request: Request) => {
        const path = new URL(request.url).pathname;
        if (path === "/api/v1/materials/parse/habr") {
          return json(200, {
            title: "Parsed title",
            authors: "Author",
            type: "article",
            link: "https://habr.com/ru/articles/1/",
          });
        }
        return json(200, path.endsWith("/tags") ? { tags: [] } : { authors: [] });
      }),
    );
    const queryClient = createQueryClient();
    queryClient.setQueryData(systemKeys.overview, overview());
    render(
      <MemoryRouter>
        <QueryClientProvider client={queryClient}>
          <AddMaterialPage />
        </QueryClientProvider>
      </MemoryRouter>,
    );

    fireEvent.change(await screen.findByLabelText("Habr or YouTube URL"), {
      target: { value: "https://habr.com/ru/articles/1/" },
    });
    fireEvent.click(screen.getByRole("button", { name: "Parse" }));

    expect(await screen.findByDisplayValue("Parsed title")).toBeTruthy();
    expect(queryClient.getQueryState(systemKeys.overview)?.isInvalidated).toBe(false);
  });

  it("names every form field", async () => {
    renderPage(<AddMaterialPage />, "/materials/add");
    await screen.findByPlaceholderText("Enter tags");

    expect(unlabelledFields()).toEqual([]);
  });

  it("marks the cached material titles stale once a material is added", async () => {
    stubAdded();
    const queryClient = renderPage(<AddMaterialPage />, "/materials/add");
    queryClient.setQueryData(materialKeys.titles, { items: {} });

    await submitMaterial();

    await waitFor(() =>
      expect(queryClient.getQueryState(materialKeys.titles)?.isInvalidated).toBe(true),
    );
  });
});
