import { act, cleanup, fireEvent, screen, waitFor, within } from "@testing-library/react";
import { Link } from "react-router-dom";
import { afterEach, describe, expect, it, vi } from "vitest";

import {
  FULL_TAGS,
  expectNoTagIsCreatedOnceFull,
  expectTagInputIsSanitized,
  renderPage,
  stubGetRoutes,
} from "../../test/tagInput";
import { noteKeys } from "../../notes/queries";
import { materialKeys } from "../../materials/queries";
import { requestsTo, stubApi } from "../../test/api";
import { AWARD_PATH, toastLines, withToaster } from "../../test/toaster";
import { UpdateNotePage } from "./UpdateNotePage";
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

const NOTE_ID = "22222222-2222-2222-2222-222222222222";
const MATERIAL_ID = "11111111-1111-1111-1111-111111111111";

const NOTE = {
  note_id: NOTE_ID,
  material_id: MATERIAL_ID,
  title: null,
  content: "Content",
  chapter: "",
  page: 1,
  tags: [],
  link_id: null,
  links_count: 0,
  cards_count: 0,
  note_number: 1,
  added_at: "2026-01-01T00:00:00",
  is_deleted: false,
};

function stubNote(tags: readonly string[]) {
  stubGetRoutes({
    [`/api/v1/notes/${NOTE_ID}`]: { note: { ...NOTE, tags } },
    "/api/v1/notes/tags": { tags: [] },
    "/api/v1/notes/possible-links": { items: [] },
    "/api/v1/materials/titles": { items: { [MATERIAL_ID]: "Title" } },
    "/api/v1/notes/similar": { items: [] },
    "/api/v1/notes/meta": { titles: {}, tags: [], material_types: {}, material_notes: {} },
  });
}

async function renderNotePage() {
  renderPage(<UpdateNotePage />, `/notes/update?note_id=${NOTE_ID}`);
  await screen.findByDisplayValue(NOTE.content);
}

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

describe("UpdateNotePage tags", () => {
  it("sanitizes the typed tag and says so", async () => {
    stubNote([]);
    await renderNotePage();

    await expectTagInputIsSanitized();
  });

  it("does not create a tag past the maximum", async () => {
    stubNote(FULL_TAGS);
    await renderNotePage();

    await expectNoTagIsCreatedOnceFull();
  });
});

describe("UpdateNotePage note strips", () => {
  const LINK_ID = "33333333-3333-3333-3333-333333333333";
  const SIMILAR_ID = "44444444-4444-4444-4444-444444444444";

  function stubStrips() {
    stubGetRoutes({
      [`/api/v1/notes/${NOTE_ID}`]: { note: { ...NOTE, tags: ["a"] } },
      "/api/v1/notes/tags": { tags: [] },
      "/api/v1/notes/possible-links": {
        items: [
          {
            note_id: LINK_ID,
            material_id: MATERIAL_ID,
            title: "Linked",
            content: "Linked content",
            tags: ["a"],
          },
        ],
      },
      "/api/v1/notes/similar": {
        items: [
          {
            note_id: SIMILAR_ID,
            material_id: MATERIAL_ID,
            title: "Similar",
            content: "Similar content",
            tags: [],
            chapter: "",
            page: 1,
          },
        ],
      },
      "/api/v1/notes/meta": { titles: {}, tags: [], material_types: {}, material_notes: {} },
      "/api/v1/materials/titles": { items: { [MATERIAL_ID]: "Title" } },
    });
  }

  it("fills the link id from a note sharing tags", async () => {
    stubStrips();
    await renderNotePage();

    const strip = await screen.findByRole("region", { name: "Notes sharing tags" });
    const pick = within(strip).getByRole("button", { name: "Link to «Linked»" });
    fireEvent.click(pick);

    expect(screen.getByDisplayValue(LINK_ID)).toBeTruthy();
    expect(pick.getAttribute("aria-pressed")).toBe("true");
    expect(pick.textContent).toBe("Linked");
  });

  it("fills the link id from a similar note", async () => {
    stubStrips();
    await renderNotePage();

    const strip = await screen.findByRole("region", { name: "Similar notes" });
    const pick = within(strip).getByRole("button", { name: "Link to «Similar»" });

    expect(pick.getAttribute("aria-pressed")).toBe("false");
    expect(pick.textContent).toBe("Link to this");
    fireEvent.click(pick);
    expect(screen.getByDisplayValue(SIMILAR_ID)).toBeTruthy();
  });

  it("opens a note of a strip in a new tab to keep the form", async () => {
    stubStrips();
    await renderNotePage();

    const strip = await screen.findByRole("region", { name: "Notes sharing tags" });
    const link = within(strip).getByRole("link", { name: "«Linked»" });

    expect(link.getAttribute("href")).toBe(`/notes/${LINK_ID}`);
    expect(link.getAttribute("target")).toBe("_blank");
    expect(link.getAttribute("rel")).toBe("noopener noreferrer");
  });
});

describe("UpdateNotePage form", () => {
  it("reports the update, stores what it has earned and expires the analytics", async () => {
    const fetchMock = stubApi({
      [`/api/v1/notes/${NOTE_ID}`]: { body: { note: NOTE } },
      [`PATCH /api/v1/notes/${NOTE_ID}`]: { status: 204 },
      "/api/v1/notes/tags": { body: { tags: [] } },
      "/api/v1/materials/titles": { body: { items: { [MATERIAL_ID]: "Title" } } },
    });
    const queryClient = renderPage(
      withToaster(<UpdateNotePage />),
      `/notes/update?note_id=${NOTE_ID}`,
    );
    const analyticsKey = materialKeys.analytics(MATERIAL_ID);
    queryClient.setQueryData(analyticsKey, {});
    const content = await screen.findByDisplayValue(NOTE.content);

    fireEvent.submit(content.closest("form")!);

    await waitFor(() => expect(requestsTo(fetchMock, AWARD_PATH)).toHaveLength(1));
    expect(toastLines()).toEqual(["Note updated."]);
    expect(queryClient.getQueryState(analyticsKey)?.isInvalidated).toBe(true);
  });

  it("names every form field", async () => {
    stubNote([]);
    await renderNotePage();

    expect(unlabelledFields()).toEqual([]);
  });

  it("keeps the typed text when the note is refetched in the background", async () => {
    stubNote([]);
    const queryClient = renderPage(<UpdateNotePage />, `/notes/update?note_id=${NOTE_ID}`);
    const content = await screen.findByDisplayValue(NOTE.content);
    fireEvent.change(content, { target: { value: "Typed by the user" } });
    stubGetRoutes({
      [`/api/v1/notes/${NOTE_ID}`]: { note: { ...NOTE, content: "Changed on the server" } },
      "/api/v1/notes/tags": { tags: [] },
      "/api/v1/notes/possible-links": { items: [] },
      "/api/v1/materials/titles": { items: { [MATERIAL_ID]: "Title" } },
      "/api/v1/notes/similar": { items: [] },
      "/api/v1/notes/meta": { titles: {}, tags: [], material_types: {}, material_notes: {} },
    });

    await act(async () => {
      await queryClient.invalidateQueries();
      // React Query notifies its observers on the next macrotask
      await new Promise((resolve) => setTimeout(resolve, 0));
    });

    expect(queryClient.getQueryData(noteKeys.byId(NOTE_ID))).toMatchObject({
      note: { content: "Changed on the server" },
    });
    expect(screen.getByDisplayValue("Typed by the user")).toBeTruthy();
  });
});

describe("UpdateNotePage of another note", () => {
  const OTHER_ID = "55555555-5555-5555-5555-555555555555";

  it("fills the form anew when the address moves to it", async () => {
    stubGetRoutes({
      [`/api/v1/notes/${NOTE_ID}`]: { note: NOTE },
      [`/api/v1/notes/${OTHER_ID}`]: {
        note: { ...NOTE, note_id: OTHER_ID, content: "Other content", chapter: "7" },
      },
      "/api/v1/notes/tags": { tags: [] },
      "/api/v1/notes/possible-links": { items: [] },
      "/api/v1/materials/titles": { items: { [MATERIAL_ID]: "Title" } },
      "/api/v1/notes/similar": { items: [] },
      "/api/v1/notes/meta": { titles: {}, tags: [], material_types: {}, material_notes: {} },
    });
    renderPage(
      <>
        <Link to={`/notes/update?note_id=${OTHER_ID}`}>Other note</Link>
        <UpdateNotePage />
      </>,
      `/notes/update?note_id=${NOTE_ID}`,
    );
    const content = await screen.findByDisplayValue(NOTE.content);
    fireEvent.change(content, { target: { value: "Typed by the user" } });

    fireEvent.click(screen.getByRole("link", { name: "Other note" }));

    expect(await screen.findByDisplayValue("Other content")).toBeTruthy();
    expect(screen.getByLabelText<HTMLInputElement>("Chapter").value).toBe("7");
    expect(screen.queryByDisplayValue("Typed by the user")).toBeNull();
  });
});

describe("UpdateNotePage of a deleted note", () => {
  it("does not let it be saved and points to where it is restored", async () => {
    stubGetRoutes({
      [`/api/v1/notes/${NOTE_ID}`]: { note: { ...NOTE, is_deleted: true } },
      "/api/v1/notes/tags": { tags: [] },
      "/api/v1/materials/titles": { items: { [MATERIAL_ID]: "Title" } },
    });
    await renderNotePage();

    expect(screen.getByRole<HTMLButtonElement>("button", { name: "Save" }).disabled).toBe(true);
    expect(screen.getByRole("link", { name: "Restore it" }).getAttribute("href")).toBe(
      `/notes/${NOTE_ID}`,
    );
    expect(screen.getAllByRole("alert")).toHaveLength(1);
  });
});
