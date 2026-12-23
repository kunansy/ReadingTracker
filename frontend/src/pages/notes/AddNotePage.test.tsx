// @vitest-environment jsdom
import { cleanup, fireEvent, screen, waitFor } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import {
  FULL_TAGS,
  addTags,
  expectNoTagIsCreatedOnceFull,
  expectTagInputIsSanitized,
  renderPage,
  stubGetRoutes,
} from "../../test/tagInput";
import { materialKeys } from "../../materials/queries";
import { requestsTo, stubApi } from "../../test/api";
import { AWARD_PATH, toastLines, withToaster } from "../../test/toaster";
import { AddNotePage } from "./AddNotePage";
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

const MATERIAL_ID = "11111111-1111-1111-1111-111111111111";

beforeEach(() => {
  localStorage.clear();
  stubGetRoutes({
    "/api/v1/notes/tags": { tags: [] },
    "/api/v1/materials/titles": { items: { [MATERIAL_ID]: "Title" } },
  });
});

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

describe("AddNotePage form", () => {
  it("reports the note, stores what it has earned and expires the analytics", async () => {
    const fetchMock = stubApi({
      "/api/v1/notes/tags": { body: { tags: [] } },
      "/api/v1/materials/titles": { body: { items: { [MATERIAL_ID]: "Title" } } },
      "POST /api/v1/notes/add": { status: 201, body: { note_id: MATERIAL_ID } },
    });
    const queryClient = renderPage(
      withToaster(<AddNotePage />),
      `/notes/add?material_id=${MATERIAL_ID}`,
    );
    const analyticsKey = materialKeys.analytics(MATERIAL_ID);
    queryClient.setQueryData(analyticsKey, {});
    const content = await screen.findByLabelText("Content");
    fireEvent.change(content, { target: { value: "A thought" } });

    fireEvent.submit(content.closest("form")!);

    await waitFor(() => expect(requestsTo(fetchMock, AWARD_PATH)).toHaveLength(1));
    expect(toastLines()).toEqual(["Note saved."]);
    expect(queryClient.getQueryState(analyticsKey)?.isInvalidated).toBe(true);
  });

  it("names every form field", async () => {
    renderPage(<AddNotePage />, "/notes/add");
    await screen.findByPlaceholderText("Enter tags");

    expect(unlabelledFields()).toEqual([]);
  });
});

describe("AddNotePage tags", () => {
  it("sanitizes the typed tag and says so", async () => {
    renderPage(<AddNotePage />, "/notes/add");

    await expectTagInputIsSanitized();
  });

  it("does not create a tag past the maximum", async () => {
    renderPage(<AddNotePage />, "/notes/add");

    await addTags(FULL_TAGS);

    await expectNoTagIsCreatedOnceFull();
  });
});
