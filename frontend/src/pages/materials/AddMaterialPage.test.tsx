// @vitest-environment jsdom
import { cleanup, fireEvent, screen, waitFor } from "@testing-library/react";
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
import { materialKeys } from "../../materials/queries";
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

  it("names every form field", async () => {
    renderPage(<AddMaterialPage />, "/materials/add");
    await screen.findByPlaceholderText("Enter tags");

    expect(unlabelledFields()).toEqual([]);
  });

  it("marks the cached material titles stale once a material is added", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn((request: Request) => {
        const path = new URL(request.url).pathname;
        if (request.method === "POST" && path === "/api/v1/materials/") {
          return json(201, {});
        }
        if (path === "/api/v1/materials/tags") {
          return json(200, { tags: [] });
        }
        return json(200, { authors: [] });
      }),
    );
    const queryClient = renderPage(<AddMaterialPage />, "/materials/add");
    queryClient.setQueryData(materialKeys.titles, { items: {} });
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

    await waitFor(() =>
      expect(queryClient.getQueryState(materialKeys.titles)?.isInvalidated).toBe(true),
    );
  });
});
