import { cleanup, fireEvent, screen, waitFor } from "@testing-library/react";
import { Link, Route, Routes } from "react-router-dom";
import { afterEach, describe, expect, it, vi } from "vitest";

import type { SearchNotesItem } from "../../api/schema";
import { renderAt, requestsTo, stubApi, type Reply } from "../../test/api";
import { AWARD_PATH, toastLines, withToaster } from "../../test/toaster";
import { noteKeys } from "../../notes/queries";
import { parseMarkdown, parseMarkdownAsTyped } from "../../utils/parseMarkdown";
import { AddCardPage } from "./AddCardPage";

vi.mock("../../utils/parseMarkdown", { spy: true });

vi.mock("../../api/client", async (importOriginal) => {
  const { withAbsoluteApi } = await import("../../test/apiClient");
  return withAbsoluteApi(importOriginal<typeof import("../../api/client")>);
});

const MATERIAL_ID = "11111111-1111-4111-8111-111111111111";
const NOTE_ID = "22222222-2222-4222-8222-222222222222";
const NOTE_WITH_CARD_ID = "33333333-3333-4333-8333-333333333333";
const SEARCH_PATH = "/api/v1/notes/search";
const ADD_CARD = "POST /api/v1/cards/";

const SOURCE = '**"Plain"** vector<int>\n\n- one -> two';

function note(noteId: string, content: string): SearchNotesItem {
  return {
    note_id: noteId,
    material_id: MATERIAL_ID,
    title: null,
    content,
    matched_words: [],
    tags: [],
    link_id: null,
    chapter: "1",
    chapter_int: 1,
    page: 7,
    links_count: 0,
    cards_count: 0,
  };
}

const ROUTES: Record<string, Reply> = {
  "/api/v1/notes/meta": {
    body: {
      titles: { [MATERIAL_ID]: "War and Peace" },
      tags: [],
      material_types: { [MATERIAL_ID]: "book" },
      material_notes: { [MATERIAL_ID]: 2 },
    },
  },
  [SEARCH_PATH]: {
    body: {
      notes: [note(NOTE_ID, SOURCE), note(NOTE_WITH_CARD_ID, "Second note")],
      chapters: {},
      total_count: 2,
      next_token: null,
    },
  },
  "/api/v1/cards/notes-with-cards": { body: { items: [NOTE_WITH_CARD_ID] } },
  // The spell checker of the textareas: nothing to correct.
  "/services/spellservice.json/checkText": { body: [] },
};

function renderPage(routes: Record<string, Reply> = {}, url = "/cards/add") {
  const fetchMock = stubApi({ ...ROUTES, ...routes });
  const queryClient = renderAt(
    withToaster(
      <>
        <Link to={`/cards/add?material_id=${MATERIAL_ID}&note_id=${NOTE_WITH_CARD_ID}`}>
          Other card
        </Link>
        <Routes>
          <Route path="/cards/add" element={<AddCardPage />} />
          <Route path="/cards" element={<p>Cards page</p>} />
        </Routes>
      </>,
    ),
    url,
  );
  return Object.assign(fetchMock, { queryClient });
}

function sentCards(fetchMock: ReturnType<typeof stubApi>): Promise<unknown>[] {
  return fetchMock.mock.calls
    .map(([request]) => request)
    .filter((request) => request.method === "POST")
    .filter((request) => new URL(request.url).pathname === "/api/v1/cards/")
    .map((request) => request.json());
}

function question(): HTMLTextAreaElement {
  return screen.getByLabelText<HTMLTextAreaElement>("Question");
}

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

describe("AddCardPage notes", () => {
  it("lists the notes and marks those that already have a card", async () => {
    renderPage();

    expect(await screen.findByText("Search notes | 2 items")).toBeTruthy();
    expect(document.getElementById(`note-${NOTE_ID}`)?.classList.contains("without_card")).toBe(
      true,
    );
    expect(
      document.getElementById(`note-${NOTE_WITH_CARD_ID}`)?.classList.contains("with_card"),
    ).toBe(true);
  });

  it("asks for the notes of the material in the URL", async () => {
    const fetchMock = renderPage({}, `/cards/add?material_id=${MATERIAL_ID}`);

    expect(await screen.findByText("«War and Peace»")).toBeTruthy();
    expect(requestsTo(fetchMock, SEARCH_PATH)[0]?.searchParams.get("material_id")).toBe(
      MATERIAL_ID,
    );
  });

  it("takes the note and its text as the question when a note is chosen", async () => {
    renderPage();
    await screen.findByText("Search notes | 2 items");

    fireEvent.click(screen.getAllByRole("button", { name: "Choose" })[0]!);
    const chosen = await screen.findByRole("button", { name: "Chosen" });

    expect(question().value).toBe(SOURCE);
    expect(chosen.getAttribute("aria-pressed")).toBe("true");
  });

  it("offers the notes as one line of text without markup", async () => {
    renderPage();
    await screen.findByText("Search notes | 2 items");

    fireEvent.focus(screen.getByRole("combobox", { name: "Note" }));
    const option = await screen.findByRole("option", { name: '"Plain" vector<int> one -> two' });
    fireEvent.click(option);

    await waitFor(() => expect(question().value).toBe(SOURCE));
  });

  it("finds a note by the characters as they are typed", async () => {
    renderPage();
    await screen.findByText("Search notes | 2 items");

    fireEvent.change(screen.getByRole("combobox", { name: "Note" }), {
      target: { value: '"plain" vector<int> one ->' },
    });

    expect(await screen.findAllByRole("option")).toHaveLength(1);
  });

  it("takes the source of the note in the URL as the question", async () => {
    renderPage({}, `/cards/add?note_id=${NOTE_ID}`);

    await waitFor(() => expect(question().value).toBe(SOURCE));
  });

  it("leaves the question empty once the reader has erased it", async () => {
    renderPage({}, `/cards/add?note_id=${NOTE_ID}`);
    await waitFor(() => expect(question().value).toBe(SOURCE));

    fireEvent.change(question(), { target: { value: "" } });
    fireEvent.change(screen.getByLabelText("Answer"), { target: { value: "Because" } });

    expect(question().value).toBe("");
  });

  it("follows the material and the note of the address", async () => {
    renderPage();
    await screen.findByText("Search notes | 2 items");

    fireEvent.click(screen.getByRole("link", { name: "Other card" }));

    await waitFor(() => expect(question().value).toBe("Second note"));
    expect(screen.getByLabelText<HTMLInputElement>("Material").value).toBe("War and Peace");
    expect(screen.getByLabelText<HTMLInputElement>("Note").value).toBe("Second note");
  });

  it("keeps a question that was already typed when a note is chosen", async () => {
    renderPage();
    await screen.findByText("Search notes | 2 items");
    fireEvent.change(question(), { target: { value: "My own question" } });

    fireEvent.click(screen.getAllByRole("button", { name: "Choose" })[0]!);
    // Choosing a note narrows the list to its material, which reloads the page.
    await screen.findByRole("button", { name: "Chosen" });

    expect(question().value).toBe("My own question");
  });

  it("does not render the notes again while a question is typed", async () => {
    renderPage();
    await screen.findByText("Search notes | 2 items");
    vi.mocked(parseMarkdown).mockClear();
    vi.mocked(parseMarkdownAsTyped).mockClear();

    fireEvent.change(question(), { target: { value: "Why?" } });

    expect(question().value).toBe("Why?");
    expect(parseMarkdown).not.toHaveBeenCalled();
    expect(parseMarkdownAsTyped).not.toHaveBeenCalled();
  });

  it("does not render the notes again when a note is chosen", async () => {
    renderPage({}, `/cards/add?material_id=${MATERIAL_ID}`);
    await screen.findByText("Search notes | 2 items");
    vi.mocked(parseMarkdown).mockClear();
    vi.mocked(parseMarkdownAsTyped).mockClear();

    fireEvent.click(screen.getAllByRole("button", { name: "Choose" })[0]!);
    await screen.findByRole("button", { name: "Chosen" });

    expect(question().value).toBe(SOURCE);
    expect(parseMarkdown).not.toHaveBeenCalled();
    expect(parseMarkdownAsTyped).not.toHaveBeenCalled();
  });

  it("shows why the notes did not load and keeps the form", async () => {
    renderPage({ [SEARCH_PATH]: { status: 500, body: { detail: "Database error" } } });

    expect((await screen.findByRole("alert")).textContent).toBe("Database error");
    expect(question()).toBeTruthy();
  });
});

describe("AddCardPage form", () => {
  async function chooseFirstNote() {
    await screen.findByText("Search notes | 2 items");
    fireEvent.click(screen.getAllByRole("button", { name: "Choose" })[0]!);
    // Choosing a note narrows the list to its material, which reloads the page.
    await screen.findByRole("button", { name: "Chosen" });
  }

  it("creates the card and returns to the cards", async () => {
    const fetchMock = renderPage({ [ADD_CARD]: { status: 201, body: { card_id: NOTE_ID } } });
    await chooseFirstNote();
    fireEvent.change(question(), { target: { value: "  What is it?  " } });
    fireEvent.change(screen.getByLabelText("Answer"), { target: { value: "A note" } });

    fireEvent.click(screen.getByRole("button", { name: "Add" }));

    expect(await screen.findByText("Cards page")).toBeTruthy();
    expect(await Promise.all(sentCards(fetchMock))).toEqual([
      { material_id: MATERIAL_ID, note_id: NOTE_ID, question: "What is it?", answer: "A note" },
    ]);
  });

  it("reports the card and stores what it has earned", async () => {
    const fetchMock = renderPage({ [ADD_CARD]: { status: 201, body: { card_id: NOTE_ID } } });
    await chooseFirstNote();

    fireEvent.click(screen.getByRole("button", { name: "Add" }));

    await waitFor(() => expect(requestsTo(fetchMock, AWARD_PATH)).toHaveLength(1));
    expect(toastLines()).toEqual(["Card added."]);
  });

  it("refreshes the notes, which carry the count of their cards", async () => {
    const fetchMock = renderPage(
      { [ADD_CARD]: { status: 201, body: { card_id: NOTE_ID } } },
      `/cards/add?material_id=${MATERIAL_ID}&note_id=${NOTE_ID}`,
    );
    await screen.findByText("Search notes | 2 items");
    const { queryClient } = fetchMock;
    const searchesBefore = requestsTo(fetchMock, SEARCH_PATH).length;
    queryClient.setQueryData(noteKeys.byId(NOTE_ID), "cached");
    fireEvent.change(question(), { target: { value: "Why?" } });

    fireEvent.submit(question().closest("form")!);

    await screen.findByText("Cards page");
    expect(queryClient.getQueryState(noteKeys.byId(NOTE_ID))?.isInvalidated).toBe(true);
    expect(requestsTo(fetchMock, SEARCH_PATH).length).toBeGreaterThan(searchesBefore);
  });

  it("sends no answer when the answer is left empty", async () => {
    const fetchMock = renderPage({ [ADD_CARD]: { status: 201, body: { card_id: NOTE_ID } } });
    await chooseFirstNote();

    fireEvent.click(screen.getByRole("button", { name: "Add" }));

    await screen.findByText("Cards page");
    expect(await Promise.all(sentCards(fetchMock))).toEqual([
      { material_id: MATERIAL_ID, note_id: NOTE_ID, question: SOURCE, answer: null },
    ]);
  });

  it("asks for a note before sending anything", async () => {
    const fetchMock = renderPage({}, `/cards/add?material_id=${MATERIAL_ID}`);
    await screen.findByText("Search notes | 2 items");
    fireEvent.change(question(), { target: { value: "What is it?" } });

    fireEvent.submit(question().closest("form")!);

    expect(await screen.findByText("Choose a valid note (UUID)")).toBeTruthy();
    expect(sentCards(fetchMock)).toEqual([]);
  });

  it("asks for a material before sending anything", async () => {
    const fetchMock = renderPage();
    await screen.findByText("Search notes | 2 items");

    fireEvent.submit(question().closest("form")!);

    expect(await screen.findByText("Choose a valid material (UUID)")).toBeTruthy();
    expect(sentCards(fetchMock)).toEqual([]);
  });

  it("shows the refusal of the server and stays on the form", async () => {
    renderPage({ [ADD_CARD]: { status: 409, body: { detail: "The record already exists" } } });
    await chooseFirstNote();

    fireEvent.click(screen.getByRole("button", { name: "Add" }));

    expect(await screen.findByText("The record already exists")).toBeTruthy();
    expect(screen.queryByText("Cards page")).toBeNull();
    await waitFor(() => {
      expect(screen.getByRole<HTMLButtonElement>("button", { name: "Add" }).disabled).toBe(false);
    });
  });
});
