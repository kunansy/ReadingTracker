import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { act, cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { ContextMenuProvider } from "../../contexts/ContextMenuContext";
import { TAG_SEPARATOR_NOTICE } from "../../tags";
import { noteKeys } from "../../notes/queries";
import { parseMarkdown } from "../../utils/parseMarkdown";
import { SearchNotesPage } from "./SearchNotesPage";

vi.mock("../../utils/parseMarkdown", { spy: true });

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

const MATERIAL_ID = "m1";
const ACTIVE_NOTE_ID = "note-active";
const OTHER_NOTE_ID = "note-other";
const LINKED_NOTE_ID = "note-linked";

type Reply = { status: number; body?: unknown };
type ActionReplies = Record<string, Reply>;

function note(noteId: string, tags: string[] = [], linkId: string | null = null) {
  return {
    note_id: noteId,
    material_id: MATERIAL_ID,
    title: null,
    content: `${noteId} content`,
    matched_words: [] as string[],
    tags,
    link_id: linkId,
    chapter: "1",
    chapter_int: 1,
    page: 1,
    links_count: 0,
    cards_count: 0,
  };
}

const SEARCH_RESPONSE = {
  notes: [note(ACTIVE_NOTE_ID, ["тег"], LINKED_NOTE_ID), note(OTHER_NOTE_ID)],
  total_count: 2,
  chapters: { [MATERIAL_ID]: ["1"] } as Record<string, string[]>,
  next_token: null as string | null,
  corrected_query: null as string | null,
};

const META_RESPONSE = {
  titles: { [MATERIAL_ID]: "Material" },
  tags: ["known_tag"],
  material_types: { [MATERIAL_ID]: "book" },
  material_notes: { [MATERIAL_ID]: 7 },
};

function reply({ status, body }: Reply): Promise<Response> {
  const payload = body === undefined ? null : JSON.stringify(body);
  return Promise.resolve(
    new Response(payload, { status, headers: { "Content-Type": "application/json" } }),
  );
}

function stubFetch(actions: ActionReplies = {}, search = SEARCH_RESPONSE, meta = META_RESPONSE) {
  const fetchMock = vi.fn((request: Request) => {
    const path = new URL(request.url).pathname.replace(/^\/api\/v1\/notes/, "");
    if (path === "/meta") {
      return reply({ status: 200, body: meta });
    }
    if (path === "/search") {
      return reply({ status: 200, body: search });
    }
    return reply(actions[`${request.method} ${path}`] ?? { status: 204 });
  });
  vi.stubGlobal("fetch", fetchMock);
  return fetchMock;
}

function renderPage(url = "/notes"): QueryClient {
  const qc = new QueryClient({
    defaultOptions: { queries: { retry: false }, mutations: { retry: false } },
  });
  render(
    <MemoryRouter initialEntries={[url]}>
      <QueryClientProvider client={qc}>
        <ContextMenuProvider>
          <SearchNotesPage />
        </ContextMenuProvider>
      </QueryClientProvider>
    </MemoryRouter>,
  );
  return qc;
}

async function pickMenuItem(noteId: string, label: string) {
  await waitFor(() => {
    expect(document.getElementById(noteId)).not.toBeNull();
  });
  fireEvent.contextMenu(document.getElementById(noteId) as HTMLElement);
  fireEvent.click(await screen.findByText(label));
}

function actionCalls(fetchMock: ReturnType<typeof stubFetch>) {
  return fetchMock.mock.calls
    .map(([request]) => request)
    .filter((request) => request.method !== "GET")
    .map((request) => `${request.method} ${new URL(request.url).pathname}`);
}

class NoopResizeObserver {
  observe() {}
  unobserve() {}
  disconnect() {}
}

beforeEach(() => {
  localStorage.clear();
  // jsdom does not scroll.
  Element.prototype.scrollIntoView = () => {};
  vi.stubGlobal("ResizeObserver", NoopResizeObserver);
});

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

describe("SearchNotesPage dictionaries", () => {
  it("takes the notes count and the known tags from the meta, not from the page of notes", async () => {
    stubFetch();
    renderPage();

    expect(await screen.findByRole("link", { name: "«Material» (7)" })).toBeTruthy();
    const tags = document.querySelectorAll("#tags option");
    expect(Array.from(tags, (option) => option.getAttribute("value"))).toEqual(["known_tag"]);
  });
});

describe("SearchNotesPage places", () => {
  it.each([
    ["audiobook", "Chapter: 1", "Minute: 1"],
    ["course", "Block: 1", "Lecture: 1"],
  ])("names the place of a note in %s", async (type, chapter, place) => {
    stubFetch({}, SEARCH_RESPONSE, { ...META_RESPONSE, material_types: { [MATERIAL_ID]: type } });
    renderPage();

    expect(await screen.findAllByText(place, { exact: false })).toHaveLength(2);
    expect(screen.getByText(chapter, { exact: false })).toBeTruthy();
  });
});

describe("SearchNotesPage query", () => {
  it("does not render the notes again while it is typed", async () => {
    stubFetch();
    renderPage();
    const input = await screen.findByRole<HTMLInputElement>("combobox", { name: "Query" });
    expect(document.querySelectorAll("div.note-content")).toHaveLength(2);
    vi.mocked(parseMarkdown).mockClear();

    fireEvent.change(input, { target: { value: "word" } });

    expect(input.value).toBe("word");
    expect(parseMarkdown).not.toHaveBeenCalled();
  });
});

describe("SearchNotesPage matched words", () => {
  it.each(["/notes?query=vector", "/notes?query=vector&mode=hybrid"])(
    "marks them in the text and leaves the code whole, %s",
    async (url) => {
      const found = {
        ...note(ACTIVE_NOTE_ID),
        content: "A vector is `vector<int>`",
        matched_words: ["vector"],
      };
      stubFetch({}, { ...SEARCH_RESPONSE, notes: [found] });
      renderPage(url);

      const mark = await screen.findByText("vector", { selector: "mark" });

      const content = mark.closest(".note-content");
      expect(content?.querySelectorAll("mark")).toHaveLength(1);
      expect(content?.querySelector("code")?.innerHTML).toBe("vector&lt;int&gt;");
    },
  );
});

describe("SearchNotesPage note references", () => {
  it("renders the tags and the linked note as in-app links", async () => {
    stubFetch();
    renderPage();

    const tag = await screen.findByRole("link", { name: "#тег" });
    const link = screen.getByRole("link", { name: `[[${LINKED_NOTE_ID}]]` });

    expect(tag.getAttribute("href")).toBe(`/notes?tags_query=${encodeURIComponent("тег")}`);
    expect(link.getAttribute("href")).toBe(`/notes/${LINKED_NOTE_ID}`);
  });

  it("renders no references for a note without tags and link", async () => {
    stubFetch();
    renderPage();

    await screen.findByRole("link", { name: "#тег" });

    expect(screen.getAllByRole("link", { name: /^#/ })).toHaveLength(1);
    expect(screen.getAllByRole("link", { name: /^\[\[/ })).toHaveLength(1);
  });

  it("previews the linked note on hover", async () => {
    const fetchMock = stubFetch({
      [`GET /${LINKED_NOTE_ID}`]: { status: 200, body: { note: { content: "linked content" } } },
    });
    renderPage();

    const link = await screen.findByRole("link", { name: `[[${LINKED_NOTE_ID}]]` });
    const ref = link.closest("p") as HTMLElement;
    fireEvent.mouseEnter(ref);

    await waitFor(() => {
      expect(ref.title).toBe("linked content");
    });
    const previewCalls = fetchMock.mock.calls.filter(
      ([request]) => new URL(request.url).pathname === `/api/v1/notes/${LINKED_NOTE_ID}`,
    );
    expect(previewCalls).toHaveLength(1);
    expect(localStorage.getItem(`link-ref-${LINKED_NOTE_ID}`)).toBeNull();
  });

  it("previews the text with typography and without markup", async () => {
    stubFetch({
      [`GET /${LINKED_NOTE_ID}`]: {
        status: 200,
        body: { note: { content: '**"a"** -> b\n\n> `"c"`' } },
      },
    });
    renderPage();
    const link = await screen.findByRole("link", { name: `[[${LINKED_NOTE_ID}]]` });
    const ref = link.closest("p") as HTMLElement;

    fireEvent.mouseEnter(ref);

    await waitFor(() => {
      expect(ref.title.split(/\s*\n\s*/)).toEqual(["«a» → b", '"c"']);
    });
  });

  it("previews the current text of a linked note that was edited", async () => {
    stubFetch({
      [`GET /${LINKED_NOTE_ID}`]: { status: 200, body: { note: { content: "before the edit" } } },
    });
    const queryClient = renderPage();
    const link = await screen.findByRole("link", { name: `[[${LINKED_NOTE_ID}]]` });
    const ref = link.closest("p") as HTMLElement;
    fireEvent.mouseEnter(ref);
    await waitFor(() => {
      expect(ref.title).toBe("before the edit");
    });
    stubFetch({
      [`GET /${LINKED_NOTE_ID}`]: { status: 200, body: { note: { content: "after the edit" } } },
    });
    await queryClient.invalidateQueries({ queryKey: noteKeys.byId(LINKED_NOTE_ID) });

    fireEvent.mouseEnter(ref);

    await waitFor(() => {
      expect(ref.title).toBe("after the edit");
    });
  });
});

describe("SearchNotesPage note id", () => {
  function stubClipboard(writeText: (text: string) => Promise<void>) {
    vi.stubGlobal("navigator", { ...navigator, clipboard: { writeText } });
  }

  it("copies the note id on click", async () => {
    const writeText = vi.fn(() => Promise.resolve());
    stubFetch();
    stubClipboard(writeText);
    renderPage();

    fireEvent.click(await screen.findByText(`Note id: ${ACTIVE_NOTE_ID}`, { exact: false }));

    expect(writeText).toHaveBeenCalledWith(ACTIVE_NOTE_ID);
  });

  it("offers the note id as a button that the keyboard reaches", async () => {
    stubFetch();
    renderPage();

    const button = await screen.findByRole("button", { name: `Note id: ${ACTIVE_NOTE_ID}` });

    expect(button.title).toBe("Copy the note id");
  });

  it("links the material title to the material", async () => {
    stubFetch();
    renderPage();

    const link = await screen.findByRole("link", { name: /«Material» \(7\)/ });

    expect(link.getAttribute("href")).toBe(`/materials/completed/${MATERIAL_ID}`);
  });

  it("says so when the note id cannot be copied", async () => {
    stubFetch();
    stubClipboard(() => Promise.reject(new Error("denied")));
    renderPage();

    fireEvent.click(await screen.findByText(`Note id: ${ACTIVE_NOTE_ID}`, { exact: false }));

    expect((await screen.findByRole("alert")).textContent).toContain(
      "Cannot copy the note id: denied",
    );
  });
});

describe("SearchNotesPage note actions", () => {
  it("offers the actions of a note without cards", async () => {
    stubFetch();
    renderPage();
    await waitFor(() => {
      expect(document.getElementById(ACTIVE_NOTE_ID)).not.toBeNull();
    });

    fireEvent.contextMenu(document.getElementById(ACTIVE_NOTE_ID) as HTMLElement);

    const items = await screen.findAllByRole("menuitem");
    expect(items.map((item) => item.textContent)).toEqual(["Open", "Edit", "Delete", "Add card"]);
  });

  it("opens the cards of a note that has some", async () => {
    const [first, ...rest] = SEARCH_RESPONSE.notes;
    stubFetch({}, { ...SEARCH_RESPONSE, notes: [{ ...first!, cards_count: 3 }, ...rest] });
    renderPage();
    await waitFor(() => {
      expect(document.getElementById(ACTIVE_NOTE_ID)).not.toBeNull();
    });

    fireEvent.contextMenu(document.getElementById(ACTIVE_NOTE_ID) as HTMLElement);

    expect(await screen.findByRole("menuitem", { name: "Open cards (3)" })).toBeTruthy();
  });

  it("deletes an active note through the API", async () => {
    const fetchMock = stubFetch();
    renderPage();

    await pickMenuItem(ACTIVE_NOTE_ID, "Delete");

    await waitFor(() => {
      expect(actionCalls(fetchMock)).toEqual([`DELETE /api/v1/notes/${ACTIVE_NOTE_ID}`]);
    });
    expect(screen.queryByRole("alert")).toBeNull();
  });

  it("shows a delete failure until it is dismissed", async () => {
    const fetchMock = stubFetch({
      [`DELETE /${ACTIVE_NOTE_ID}`]: {
        status: 409,
        body: { detail: "Note is linked from 2 notes" },
      },
    });
    renderPage();

    await pickMenuItem(ACTIVE_NOTE_ID, "Delete");

    const alert = await screen.findByRole("alert");
    expect(alert.textContent).toContain("Note is linked from 2 notes");
    expect(actionCalls(fetchMock)).toEqual([`DELETE /api/v1/notes/${ACTIVE_NOTE_ID}`]);

    fireEvent.click(screen.getByRole("button", { name: "Dismiss error" }));

    await waitFor(() => {
      expect(screen.queryByRole("alert")).toBeNull();
    });
  });
});

describe("SearchNotesPage query autocompletion", () => {
  async function typeQuery(value: string) {
    const input = await screen.findByPlaceholderText("Enter a query");
    fireEvent.change(input, { target: { value } });
  }

  function hints(): string[] {
    const options = document.querySelectorAll("#search-note-hints option");
    return Array.from(options, (option) => option.getAttribute("value") ?? "");
  }

  it("lists the suggestions", async () => {
    stubFetch({
      "GET /autocompletion": { status: 200, body: { autocompletions: ["alpha", "beta"] } },
    });
    renderPage();

    await typeQuery("al");

    await waitFor(() => {
      expect(hints()).toEqual(["alpha", "beta"]);
    });
  });

  it("lists every suggestion once, without the markup but as typed", async () => {
    stubFetch({
      "GET /autocompletion": {
        status: 200,
        body: { autocompletions: ["**alpha** -> b", "- alpha\n- -> b", '"al" <int>', "---"] },
      },
    });
    renderPage();

    await typeQuery("al");

    await waitFor(() => {
      expect(hints()).toEqual(["alpha -> b", '"al" <int>']);
    });
  });

  it.each([
    ["a failed request", { status: 500, body: { detail: "boom" } }],
    ["an empty body", { status: 200 }],
  ])("clears the suggestions and reports %s", async (_name, failure: Reply) => {
    const actions: ActionReplies = {
      "GET /autocompletion": { status: 200, body: { autocompletions: ["alpha"] } },
    };
    stubFetch(actions);
    renderPage();
    await typeQuery("al");
    await waitFor(() => {
      expect(hints()).toEqual(["alpha"]);
    });

    actions["GET /autocompletion"] = failure;
    await typeQuery("alp");

    await waitFor(() => {
      expect(hints()).toEqual([]);
    });
    expect((await screen.findByRole("alert")).textContent).toContain("Autocomplete unavailable");
  });

  it("hides the autocomplete error after a successful request", async () => {
    const actions: ActionReplies = {
      "GET /autocompletion": { status: 500, body: { detail: "boom" } },
    };
    stubFetch(actions);
    renderPage();
    await typeQuery("al");
    expect((await screen.findByRole("alert")).textContent).toContain("boom");

    actions["GET /autocompletion"] = { status: 200, body: { autocompletions: ["alpha"] } };
    await typeQuery("alp");

    await waitFor(() => {
      expect(hints()).toEqual(["alpha"]);
    });
    expect(screen.queryByRole("alert")).toBeNull();
  });

  it("drops the suggestions and the error when the input is cleared", async () => {
    stubFetch({ "GET /autocompletion": { status: 500, body: { detail: "boom" } } });
    renderPage();
    await typeQuery("al");
    expect((await screen.findByRole("alert")).textContent).toContain("boom");

    await typeQuery("");

    await waitFor(() => {
      expect(screen.queryByRole("alert")).toBeNull();
    });
    expect(hints()).toEqual([]);
  });

  it("keeps the suggestions of the latest input when an older response arrives late", async () => {
    const pending = new Map<string, (r: Response) => void>();
    const fetchMock = vi.fn((request: Request) => {
      const url = new URL(request.url);
      if (url.pathname.endsWith("/autocompletion")) {
        const q = url.searchParams.get("query") ?? "";
        return new Promise<Response>((resolve) => pending.set(q, resolve));
      }
      const body = url.pathname.endsWith("/meta") ? META_RESPONSE : SEARCH_RESPONSE;
      return reply({ status: 200, body });
    });
    vi.stubGlobal("fetch", fetchMock);
    const answer = (q: string, autocompletions: string[]) =>
      pending.get(q)?.(
        new Response(JSON.stringify({ autocompletions }), {
          status: 200,
          headers: { "Content-Type": "application/json" },
        }),
      );
    renderPage();

    await typeQuery("al");
    await waitFor(() => {
      expect(pending.has("al")).toBe(true);
    });
    await typeQuery("alp");
    await waitFor(() => {
      expect(pending.has("alp")).toBe(true);
    });
    answer("alp", ["alpha"]);
    await waitFor(() => {
      expect(hints()).toEqual(["alpha"]);
    });
    await act(async () => {
      answer("al", ["alarm"]);
    });

    expect(hints()).toEqual(["alpha"]);
  });
});

describe("SearchNotesPage corrected query", () => {
  it("says which query was searched instead of the typed one", async () => {
    stubFetch({}, { ...SEARCH_RESPONSE, corrected_query: "собака" });

    renderPage("/notes?query=сабака");

    const notice = await screen.findByRole("status");
    expect(notice.textContent).toBe("Nothing found for «сабака». Showing the notes for «собака».");
  });

  it("says nothing when the typed query was searched", async () => {
    stubFetch();

    renderPage("/notes?query=собака");

    await screen.findByText(`Note id: ${ACTIVE_NOTE_ID}`);
    expect(screen.queryByRole("status")).toBeNull();
  });
});

describe("SearchNotesPage search request", () => {
  it("sends the filters from the URL and omits the empty ones", async () => {
    const fetchMock = stubFetch();
    renderPage(`/notes?material_id=${MATERIAL_ID}&query=foo&tags_query=`);

    await waitFor(() => {
      expect(document.getElementById(ACTIVE_NOTE_ID)).not.toBeNull();
    });
    const params = fetchMock.mock.calls
      .map(([request]) => new URL(request.url))
      .filter((url) => url.pathname === "/api/v1/notes/search")
      .map((url) => url.searchParams);

    expect(params.length).toBeGreaterThan(0);
    for (const p of params) {
      expect(p.get("material_id")).toBe(MATERIAL_ID);
      expect(p.get("query")).toBe("foo");
      expect(p.has("tags_query")).toBe(false);
    }
  });

  it("normalizes the typed tags before searching and says so", async () => {
    const fetchMock = stubFetch();
    renderPage("/notes");
    await waitFor(() => {
      expect(document.getElementById(ACTIVE_NOTE_ID)).not.toBeNull();
    });

    const input = screen.getByPlaceholderText<HTMLInputElement>("Enter tags");
    fireEvent.change(input, { target: { value: "c++ #Тег" } });
    fireEvent.submit(input.form as HTMLFormElement);

    await waitFor(() => {
      const sent = fetchMock.mock.calls
        .map(([request]) => new URL(request.url))
        .filter((url) => url.pathname === "/api/v1/notes/search")
        .map((url) => url.searchParams.get("tags_query"));
      expect(sent).toContain("c тег");
    });
    expect(screen.getByText(TAG_SEPARATOR_NOTICE)).not.toBeNull();
  });
});

function searchRequests(fetchMock: ReturnType<typeof stubFetch>) {
  return fetchMock.mock.calls
    .map(([request]) => new URL(request.url))
    .filter((url) => url.pathname === "/api/v1/notes/search")
    .map((url) => url.searchParams);
}

describe("SearchNotesPage chapters", () => {
  const CHAPTERS_RESPONSE = {
    ...SEARCH_RESPONSE,
    total_count: 3,
    chapters: { [MATERIAL_ID]: ["", "1", "2"] },
  };
  const MATERIAL_URL = `/notes?material_id=${MATERIAL_ID}`;

  function searchCalls(fetchMock: ReturnType<typeof stubFetch>) {
    return fetchMock.mock.calls
      .map(([request]) => new URL(request.url))
      .filter((url) => url.pathname.endsWith("/search"))
      .map((url) => url.searchParams);
  }

  const chaptersNav = () => screen.queryByRole("navigation", { name: "Chapters" });

  it("offers the chapters of the chosen material", async () => {
    stubFetch({}, CHAPTERS_RESPONSE);
    renderPage(MATERIAL_URL);

    const nav = await screen.findByRole("navigation", { name: "Chapters" });

    expect(
      within(nav)
        .getAllByRole("link")
        .map((link) => link.textContent),
    ).toEqual(["All chapters", "No chapter", "Chapter 1", "Chapter 2"]);
  });

  it.each([
    ["no material is chosen", "/notes", CHAPTERS_RESPONSE],
    ["a chapter has no material", "/notes?chapter=1", CHAPTERS_RESPONSE],
    ["the notes are ranked", `${MATERIAL_URL}&query=a&mode=semantic`, CHAPTERS_RESPONSE],
    ["there is one chapter", MATERIAL_URL, SEARCH_RESPONSE],
  ])("offers no chapters when %s", async (_, url, response) => {
    stubFetch({}, response);
    renderPage(url);

    await screen.findAllByText(/Note id:/);

    expect(chaptersNav()).toBeNull();
  });

  it("does not ask for a chapter without a material", async () => {
    const fetchMock = stubFetch({}, CHAPTERS_RESPONSE);
    renderPage("/notes?chapter=1");

    await screen.findAllByText(/Note id:/);

    expect(searchCalls(fetchMock).map((params) => params.has("chapter"))).toEqual([false]);
  });

  it("shows the notes of the picked chapter from the first page, with the other filters", async () => {
    const fetchMock = stubFetch({}, { ...CHAPTERS_RESPONSE, next_token: "second" });
    renderPage(`${MATERIAL_URL}&query=foo`);
    fireEvent.click((await screen.findAllByRole("button", { name: "Next »" }))[0] as HTMLElement);
    await waitFor(() => {
      expect(searchCalls(fetchMock).at(-1)?.get("next_token")).toBe("second");
    });

    fireEvent.click(screen.getByRole("link", { name: "Chapter 2" }));

    await waitFor(() => {
      expect(searchCalls(fetchMock).at(-1)?.get("chapter")).toBe("2");
    });
    const last = searchCalls(fetchMock).at(-1);
    expect(last?.has("next_token")).toBe(false);
    expect(last?.get("query")).toBe("foo");
    expect(last?.get("material_id")).toBe(MATERIAL_ID);
  });

  it("asks for the notes without a chapter by an empty one", async () => {
    const fetchMock = stubFetch({}, CHAPTERS_RESPONSE);
    renderPage(`${MATERIAL_URL}&chapter=`);

    const link = await screen.findByRole("link", { name: "No chapter" });

    expect(link.getAttribute("aria-current")).toBe("true");
    expect(searchCalls(fetchMock).map((params) => params.get("chapter"))).toEqual([""]);
  });

  it("counts the notes of the chapter and keeps the total of the material in its title", async () => {
    stubFetch({}, CHAPTERS_RESPONSE);
    renderPage(`${MATERIAL_URL}&chapter=1`);

    expect(await screen.findByText("1 / 3")).toBeTruthy();
    expect(screen.getByRole("link", { name: "«Material» (7)" })).toBeTruthy();
  });

  it("keeps the way back when the chapter has no notes", async () => {
    stubFetch({}, { ...CHAPTERS_RESPONSE, notes: [], chapters: {} });
    renderPage(`${MATERIAL_URL}&chapter=9`);

    expect(await screen.findByText("No notes found")).toBeTruthy();
    expect(screen.getByRole("link", { name: "All chapters" }).getAttribute("href")).toBe(
      MATERIAL_URL,
    );
  });

  const chapterField = () => screen.findByLabelText<HTMLSelectElement>("Chapter");
  const submit = () => fireEvent.click(screen.getByRole("button", { name: "Search" }));

  it("offers the chapters of the menu in the form", async () => {
    stubFetch({}, CHAPTERS_RESPONSE);
    renderPage(`${MATERIAL_URL}&chapter=1`);

    const field = await chapterField();

    expect([...field.options].map((option) => option.text)).toEqual([
      "All chapters",
      "No chapter",
      "Chapter 1",
      "Chapter 2",
    ]);
    expect(field.selectedOptions[0]?.text).toBe("Chapter 1");
  });

  it("has no chapter field without a material", async () => {
    stubFetch({}, CHAPTERS_RESPONSE);
    renderPage("/notes");

    await screen.findAllByText(/Note id:/);

    expect(screen.queryByLabelText("Chapter")).toBeNull();
  });

  it.each([
    ["Chapter 2", "2"],
    ["No chapter", ""],
    ["All chapters", null],
  ])("searches in %s chosen in the form", async (label, expected) => {
    const fetchMock = stubFetch({}, CHAPTERS_RESPONSE);
    renderPage(`${MATERIAL_URL}&chapter=1`);
    const field = await chapterField();
    const option = [...field.options].find(({ text }) => text === label);

    fireEvent.change(field, { target: { value: option?.value } });
    fireEvent.change(screen.getByLabelText("Query"), { target: { value: "foo" } });
    submit();

    await waitFor(() => {
      expect(searchCalls(fetchMock).at(-1)?.get("query")).toBe("foo");
    });
    expect(searchCalls(fetchMock).at(-1)?.get("chapter")).toBe(expected);
  });

  it("searches by meaning in the chosen chapter", async () => {
    const fetchMock = stubFetch({}, CHAPTERS_RESPONSE);
    renderPage(`${MATERIAL_URL}&chapter=2&query=foo&mode=semantic`);

    expect((await chapterField()).selectedOptions[0]?.text).toBe("Chapter 2");
    expect(searchCalls(fetchMock).at(-1)?.get("chapter")).toBe("2");
  });

  it("forgets the chapter when another material is chosen", async () => {
    const fetchMock = stubFetch({}, CHAPTERS_RESPONSE);
    renderPage(`${MATERIAL_URL}&chapter=1`);

    fireEvent.change(await screen.findByLabelText("Material"), { target: { value: "other" } });
    submit();

    await waitFor(() => {
      expect(searchCalls(fetchMock).at(-1)?.get("material_id")).toBe("other");
    });
    expect(searchCalls(fetchMock).at(-1)?.has("chapter")).toBe(false);
  });

  it("follows the menu and keeps what is typed", async () => {
    stubFetch({}, CHAPTERS_RESPONSE);
    renderPage(MATERIAL_URL);
    fireEvent.change(await screen.findByLabelText("Query"), { target: { value: "draft" } });

    fireEvent.click(screen.getByRole("link", { name: "Chapter 2" }));

    await waitFor(async () => {
      expect((await chapterField()).selectedOptions[0]?.text).toBe("Chapter 2");
    });
    expect(screen.getByLabelText<HTMLInputElement>("Query").value).toBe("draft");
  });

  it("keeps a chosen chapter that the query leaves without notes", async () => {
    stubFetch({}, CHAPTERS_RESPONSE);
    renderPage(`${MATERIAL_URL}&chapter=9`);

    expect((await chapterField()).selectedOptions[0]?.text).toBe("Chapter 9");
  });

  it.each([
    ["scrolls back to the start of the notes when it is above the screen", -500, 1],
    ["does not scroll when the start of the notes is on the screen", 100, 0],
  ])("%s", async (_, top, scrolls) => {
    const scrollIntoView = vi.fn();
    Element.prototype.scrollIntoView = scrollIntoView;
    stubFetch({}, CHAPTERS_RESPONSE);
    renderPage(MATERIAL_URL);
    const link = await screen.findByRole("link", { name: "Chapter 2" });
    const rect = vi
      .spyOn(Element.prototype, "getBoundingClientRect")
      .mockReturnValue(new DOMRect(0, top, 100, 100));

    fireEvent.click(link);
    rect.mockRestore();

    expect(scrollIntoView).toHaveBeenCalledTimes(scrolls);
  });
});

describe("SearchNotesPage search by meaning", () => {
  const RANKED_RESPONSE = {
    ...SEARCH_RESPONSE,
    // the best note is on a later page of the material than the second one
    notes: [
      { ...note(OTHER_NOTE_ID), page: 9 },
      { ...note(ACTIVE_NOTE_ID), page: 1 },
    ],
    chapters: {},
  };

  it("asks for one longer page of the best notes", async () => {
    const fetchMock = stubFetch({}, RANKED_RESPONSE);
    renderPage("/notes?query=foo&mode=semantic");

    await waitFor(() => {
      expect(document.getElementById(ACTIVE_NOTE_ID)).not.toBeNull();
    });

    for (const params of searchRequests(fetchMock)) {
      expect(params.get("mode")).toBe("semantic");
      expect(params.get("page_size")).toBe("20");
      expect(params.has("next_token")).toBe(false);
      expect(params.has("order")).toBe(false);
    }
  });

  it("keeps the notes in the order of the ranking", async () => {
    stubFetch({}, RANKED_RESPONSE);
    renderPage("/notes?query=foo&mode=hybrid");

    await waitFor(() => {
      expect(document.getElementById(ACTIVE_NOTE_ID)).not.toBeNull();
    });

    const shown = [...document.querySelectorAll("div.note")].map((el) => el.id);
    expect(shown).toEqual([OTHER_NOTE_ID, ACTIVE_NOTE_ID]);
    expect(screen.getByRole("status").textContent).toBe("Ranked by relevance · 2");
    expect(screen.queryByText(/best first/)).toBeNull();
    const ranks = [...document.querySelectorAll("div.note .rank-badge")].map((el) => [
      el.textContent,
      el.getAttribute("aria-label"),
    ]);
    expect(ranks).toEqual([
      ["#1", "Rank 1 of 2"],
      ["#2", "Rank 2 of 2"],
    ]);
    expect(screen.queryByText("1 / 2")).toBeNull();
    expect(screen.getAllByRole("link", { name: "«Material»" })).toHaveLength(2);
  });

  it("offers no pages and no chapters for a ranking", async () => {
    stubFetch(
      {},
      { ...RANKED_RESPONSE, next_token: "ignored", chapters: { [MATERIAL_ID]: ["1"] } },
    );
    renderPage("/notes?query=foo&mode=semantic");

    await waitFor(() => {
      expect(document.getElementById(ACTIVE_NOTE_ID)).not.toBeNull();
    });

    expect(screen.queryByRole("navigation")).toBeNull();
    expect(screen.queryByText("Menu")).toBeNull();
  });

  it("lists the notes by words when there is no query to rank by", async () => {
    const fetchMock = stubFetch();
    renderPage("/notes?mode=semantic");

    await waitFor(() => {
      expect(document.getElementById(ACTIVE_NOTE_ID)).not.toBeNull();
    });

    for (const params of searchRequests(fetchMock)) {
      expect(params.has("mode")).toBe(false);
      expect(params.get("page_size")).toBe("10");
    }
  });

  it.each(["fuzzy", "toString"])("ignores the mode %s it does not know", async (mode) => {
    const fetchMock = stubFetch();
    renderPage(`/notes?query=foo&mode=${mode}`);

    await waitFor(() => {
      expect(document.getElementById(ACTIVE_NOTE_ID)).not.toBeNull();
    });

    expect(searchRequests(fetchMock).every((params) => !params.has("mode"))).toBe(true);
    expect(screen.getByRole<HTMLInputElement>("radio", { name: "By words" }).checked).toBe(true);
  });

  it("offers every search mode at once, as a group of choices", async () => {
    stubFetch();
    renderPage("/notes?query=foo&mode=hybrid");

    const group = await screen.findByRole("group", { name: "Search mode" });
    const choices = within(group).getAllByRole<HTMLInputElement>("radio");
    expect(choices.map((choice) => choice.value)).toEqual(["fulltext", "semantic", "hybrid"]);
    expect(choices.filter((choice) => choice.checked).map((choice) => choice.value)).toEqual([
      "hybrid",
    ]);
  });

  it("searches in the mode chosen in the form", async () => {
    const fetchMock = stubFetch();
    renderPage("/notes");
    await waitFor(() => {
      expect(document.getElementById(ACTIVE_NOTE_ID)).not.toBeNull();
    });

    const query = screen.getByPlaceholderText<HTMLInputElement>("Enter a query");
    fireEvent.change(query, { target: { value: "what it is about" } });
    fireEvent.click(screen.getByRole("radio", { name: "By meaning" }));
    fireEvent.submit(query.form as HTMLFormElement);

    await waitFor(() => {
      const sent = searchRequests(fetchMock).map(
        (params) => `${params.get("query")}|${params.get("mode")}`,
      );
      expect(sent).toContain("what it is about|semantic");
    });
    const chosen = await screen.findByRole<HTMLInputElement>("radio", { name: "By meaning" });
    expect(chosen.checked).toBe(true);
  });

  it("forgets the mode when the query is cleared", async () => {
    const fetchMock = stubFetch({}, RANKED_RESPONSE);
    renderPage("/notes?query=foo&mode=semantic");
    await waitFor(() => {
      expect(document.getElementById(ACTIVE_NOTE_ID)).not.toBeNull();
    });

    const query = screen.getByPlaceholderText<HTMLInputElement>("Enter a query");
    fireEvent.change(query, { target: { value: "" } });
    fireEvent.submit(query.form as HTMLFormElement);

    await waitFor(() => {
      expect(searchRequests(fetchMock).some((params) => !params.has("query"))).toBe(true);
    });
    await waitFor(() => {
      expect(screen.getByRole<HTMLInputElement>("radio", { name: "By words" }).checked).toBe(true);
    });
    const listed = searchRequests(fetchMock).filter((params) => !params.has("query"));
    expect(listed.every((params) => !params.has("mode"))).toBe(true);
  });

  it("leads back to the search by words when the ranking is refused", async () => {
    const fetchMock = vi.fn((request: Request) => {
      const url = new URL(request.url);
      if (url.pathname.endsWith("/meta")) {
        return reply({ status: 200, body: META_RESPONSE });
      }
      if (url.searchParams.has("mode")) {
        return reply({ status: 501, body: { detail: "The search by meaning is off" } });
      }
      return reply({ status: 200, body: SEARCH_RESPONSE });
    });
    vi.stubGlobal("fetch", fetchMock);
    renderPage("/notes?query=foo&mode=semantic");

    expect((await screen.findByRole("alert")).textContent).toBe("The search by meaning is off");
    fireEvent.click(screen.getByRole("link", { name: "Search by words" }));

    await waitFor(() => {
      expect(document.getElementById(ACTIVE_NOTE_ID)).not.toBeNull();
    });
    expect(screen.getByPlaceholderText<HTMLInputElement>("Enter a query").value).toBe("foo");
  });
});
