import { act, cleanup, fireEvent, screen, waitFor } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import {
  FULL_TAGS,
  addTags,
  expectNoTagIsCreatedOnceFull,
  expectTagInputIsSanitized,
  renderPage,
  stubGetRoutes,
} from "../../test/tagInput";
import { ContextMenuProvider } from "../../contexts/ContextMenuContext";
import { LONG_PRESS_MS } from "../../hooks/useLongPress";
import { materialKeys } from "../../materials/queries";
import { requestsTo, stubApi, type Reply } from "../../test/api";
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
const NOTE_ID = "22222222-2222-2222-2222-222222222222";
const ADD_NOTE = "POST /api/v1/notes/add";

const PAGE = (
  <ContextMenuProvider>
    <AddNotePage />
  </ContextMenuProvider>
);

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
      [ADD_NOTE]: { status: 201, body: { note_id: MATERIAL_ID } },
    });
    const queryClient = renderPage(withToaster(PAGE), `/notes/add?material_id=${MATERIAL_ID}`);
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
    renderPage(PAGE, "/notes/add");
    await screen.findByPlaceholderText("Enter tags");

    expect(unlabelledFields()).toEqual([]);
  });

  it("keeps the form mounted while tags reload for another chosen material", async () => {
    const OTHER_ID = "33333333-3333-3333-3333-333333333333";
    stubApi({
      "/api/v1/materials/titles": {
        body: { items: { [MATERIAL_ID]: "First", [OTHER_ID]: "Second" } },
      },
      "/api/v1/notes/tags": (request) =>
        new URL(request.url).searchParams.get("material_id") === OTHER_ID
          ? new Promise<Reply>(() => {})
          : { body: { tags: [] } },
    });
    renderPage(PAGE, `/notes/add?material_id=${MATERIAL_ID}`);
    const content = await screen.findByLabelText("Content");
    fireEvent.change(content, { target: { value: "In progress" } });

    const materialInput = screen.getByLabelText("Material");
    fireEvent.focus(materialInput);
    fireEvent.change(materialInput, { target: { value: "Second" } });
    fireEvent.click(await screen.findByRole("option", { name: "Second" }));

    expect(screen.getByLabelText("Content")).toBe(content);
    expect(field("Content").value).toBe("In progress");
    expect(screen.queryByText("Loading…")).toBeNull();
  });
});

function stubAddNote(reply: Reply | ((request: Request) => Reply | Promise<Reply>)) {
  return stubApi({
    "/api/v1/notes/tags": { body: { tags: [] } },
    "/api/v1/materials/titles": { body: { items: { [MATERIAL_ID]: "Title" } } },
    [ADD_NOTE]: reply,
  });
}

function field(label: string): HTMLInputElement {
  return screen.getByLabelText<HTMLInputElement>(label);
}

function type(label: string, value: string): void {
  fireEvent.change(field(label), { target: { value } });
}

async function submitNote(content: string): Promise<void> {
  await screen.findByLabelText("Content");
  type("Content", content);
  fireEvent.submit(field("Content").closest("form")!);
}

function chooseAction(name: string): void {
  fireEvent.click(screen.getByRole("button", { name: "Actions" }));
  fireEvent.click(screen.getByRole("menuitem", { name }));
}

describe("AddNotePage created note menu", () => {
  const url = `/notes/add?material_id=${MATERIAL_ID}`;
  const createdText = `Note '${NOTE_ID}' created`;
  const created: Reply = { status: 201, body: { note_id: NOTE_ID } };

  it.each([
    ["Open", `/notes/${NOTE_ID}`],
    ["Edit", `/notes/${NOTE_ID}/update`],
  ])("%s opens the note in a new tab and keeps the form", async (name, path) => {
    const open = vi.fn();
    vi.stubGlobal("open", open);
    stubAddNote(created);
    renderPage(PAGE, url);
    await submitNote("First");
    await screen.findByText(createdText);
    type("Content", "Second");

    chooseAction(name);

    expect(open).toHaveBeenCalledExactlyOnceWith(path, "_blank", "noopener");
    expect(field("Content").value).toBe("Second");
  });

  it("links the next note to the created one and keeps the rest of the form", async () => {
    const bodies: unknown[] = [];
    stubAddNote(async (request) => {
      bodies.push(await request.json());
      return created;
    });
    renderPage(PAGE, url);
    await submitNote("First");
    await screen.findByText(createdText);
    type("Title", "Next");
    type("Content", "Second");
    type("Chapter", "4");
    type("Page", "7");

    chooseAction("Add link");

    expect(field("Linked note id").value).toBe(NOTE_ID);
    expect(field("Title").value).toBe("Next");
    expect(field("Content").value).toBe("Second");
    expect(field("Chapter").value).toBe("4");
    expect(field("Page").value).toBe("7");

    fireEvent.submit(field("Content").closest("form")!);
    await waitFor(() => expect(bodies).toHaveLength(2));
    expect(bodies[1]).toMatchObject({ content: "Second", link_id: NOTE_ID });
  });

  it("opens with a right click on the alert", async () => {
    stubAddNote(created);
    renderPage(PAGE, url);
    await submitNote("First");

    fireEvent.contextMenu(await screen.findByText(createdText));

    expect(screen.getAllByRole("menuitem").map((item) => item.textContent)).toEqual([
      "Open",
      "Edit",
      "Add link",
    ]);
  });

  it("opens with a long press on the alert", async () => {
    stubAddNote(created);
    renderPage(PAGE, url);
    await submitNote("First");
    const alert = await screen.findByText(createdText);
    // jsdom has no PointerEvent, so fireEvent.pointerDown would drop pointerType.
    const press = new MouseEvent("pointerdown", { bubbles: true });
    Object.defineProperty(press, "pointerType", { value: "touch" });

    vi.useFakeTimers();
    try {
      fireEvent(alert, press);
      act(() => {
        vi.advanceTimersByTime(LONG_PRESS_MS);
      });
    } finally {
      vi.useRealTimers();
    }

    expect(screen.getByRole("menuitem", { name: "Open" })).not.toBeNull();
  });

  it("has no menu while a note is being created", async () => {
    let replies = 0;
    stubAddNote(() => {
      replies += 1;
      return replies === 1 ? created : new Promise<Reply>(() => {});
    });
    renderPage(PAGE, url);
    await submitNote("First");
    await screen.findByText(createdText);

    await submitNote("Second");

    const pending = await screen.findByText("Pending...", { selector: ".alert" });
    expect(screen.queryByText(createdText)).toBeNull();
    expect(screen.queryByRole("button", { name: "Actions" })).toBeNull();
    fireEvent.contextMenu(pending);
    expect(screen.queryByRole("menu")).toBeNull();
  });

  it("replaces the alert with the error when the note is refused", async () => {
    stubAddNote({ status: 400, body: { detail: "Refused" } });
    renderPage(PAGE, url);

    await submitNote("First");

    expect(await screen.findByText(/Refused/)).not.toBeNull();
    expect(document.querySelector(".alert")).toBeNull();
    expect(screen.queryByRole("button", { name: "Actions" })).toBeNull();
  });
});

describe("AddNotePage location fields", () => {
  it.each([
    ["book", "Chapter", "Page"],
    ["lecture", "Chapter", "Minute"],
    ["audiobook", "Chapter", "Minute"],
    ["course", "Block", "Lecture"],
  ])("names them after the type of the material: %s", async (materialType, chapter, page) => {
    let reply: (value: Reply) => void = () => {};
    stubApi({
      "/api/v1/notes/tags": { body: { tags: [] } },
      "/api/v1/materials/titles": { body: { items: { [MATERIAL_ID]: "Title" } } },
      [`/api/v1/materials/${MATERIAL_ID}`]: () =>
        new Promise<Reply>((resolve) => {
          reply = resolve;
        }),
    });
    renderPage(PAGE, `/notes/add?material_id=${MATERIAL_ID}`);
    await screen.findByLabelText("Content");
    expect(field("Chapter").placeholder).toBe("Enter a chapter");
    expect(field("Page").placeholder).toBe("Enter a page");

    reply({ body: { material: { material_id: MATERIAL_ID, material_type: materialType } } });

    expect(await screen.findByLabelText(chapter)).toBeTruthy();
    expect(await screen.findByLabelText(page)).toBeTruthy();
  });
});

describe("AddNotePage duplicate title", () => {
  it("shows the id of the stored note and keeps the typed one", async () => {
    const detail = `AlreadyExistsError: Note already exists, id=${NOTE_ID}`;
    stubAddNote({ status: 409, body: { detail, existing_id: NOTE_ID } });
    renderPage(PAGE, `/notes/add?material_id=${MATERIAL_ID}`);

    await submitNote("First");

    expect(await screen.findByText(detail)).not.toBeNull();
    expect(field("Content").value).toBe("First");
  });
});

describe("AddNotePage tags", () => {
  it("sanitizes the typed tag and says so", async () => {
    renderPage(PAGE, "/notes/add");

    await expectTagInputIsSanitized();
  });

  it("does not create a tag past the maximum", async () => {
    renderPage(PAGE, "/notes/add");

    await addTags(FULL_TAGS);

    await expectNoTagIsCreatedOnceFull();
  });
});
