import { cleanup, fireEvent, screen, waitFor } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";

import type { ListCardsItem, ListCardsResponse } from "../../api/schema";
import { renderAt, requestsTo, stubApi, type Reply } from "../../test/api";
import { ListCardsPage } from "./ListCardsPage";

vi.mock("../../api/client", async (importOriginal) => {
  const { withAbsoluteApi } = await import("../../test/apiClient");
  return withAbsoluteApi(importOriginal<typeof import("../../api/client")>);
});

const MATERIAL_ID = "11111111-1111-4111-8111-111111111111";
const NOTE_ID = "22222222-2222-4222-8222-222222222222";
const CARDS_PATH = "/api/v1/cards/";
const TITLES_PATH = "/api/v1/materials/with-cards-titles";

function card(fields: Partial<ListCardsItem> = {}): ListCardsItem {
  return {
    card_id: "33333333-3333-4333-8333-333333333333",
    note_id: NOTE_ID,
    material_id: MATERIAL_ID,
    question: "What is **bold**?",
    answer: "An _answer_",
    added_at: "2026-01-02T03:04:05Z",
    note_title: null,
    note_content: "Note text",
    note_chapter: "3",
    note_page: 42,
    material_title: "War and Peace",
    material_authors: "Tolstoy",
    material_type: "book",
    ...fields,
  };
}

function page(fields: Partial<ListCardsResponse> = {}): ListCardsResponse {
  return { items: [card()], total_count: 1, next_token: null, ...fields };
}

function stub(cards: Reply | ((request: Request) => Reply) = { body: page() }) {
  return stubApi({
    [CARDS_PATH]: cards,
    [TITLES_PATH]: { body: { items: { [MATERIAL_ID]: "War and Peace" } } },
  });
}

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

describe("ListCardsPage", () => {
  it("renders the question, the answer and the note of a card", async () => {
    stub();
    renderAt(<ListCardsPage />, "/cards");

    expect(await screen.findByText("Total 1 cards found")).toBeTruthy();
    expect(document.querySelector(".question strong")?.textContent).toBe("bold");
    expect(document.querySelector(".answer.note-content em")?.textContent).toBe("answer");
    expect(screen.getByText("Note text")).toBeTruthy();
    expect(screen.getByText("«War and Peace»/Tolstoy/book")).toBeTruthy();
    expect(screen.getByText("Chapter: 3")).toBeTruthy();
    expect(screen.getByText("Page: 42")).toBeTruthy();
    expect(screen.getByRole("link", { name: `Note ID: ${NOTE_ID}` }).getAttribute("href")).toBe(
      `/notes/${NOTE_ID}`,
    );
  });

  it.each([
    ["audiobook", "Chapter: 3", "Minute: 42"],
    ["course", "Block: 3", "Lecture: 42"],
  ] as const)("names the place in %s as its notes do", async (type, chapter, place) => {
    stub({ body: page({ items: [card({ material_type: type })] }) });
    renderAt(<ListCardsPage />, "/cards");

    expect(await screen.findByText(chapter)).toBeTruthy();
    expect(screen.getByText(place)).toBeTruthy();
  });

  it("leaves the answer out of a card that has none", async () => {
    stub({ body: page({ items: [card({ answer: null })] }) });
    renderAt(<ListCardsPage />, "/cards");

    await screen.findByText("Total 1 cards found");

    expect(document.querySelectorAll(".answer.note-content")).toHaveLength(1);
  });

  it("does not run a script that came in a card", async () => {
    stub({
      body: page({
        items: [card({ question: '<img src="x" onerror="window.pwned = true">question' })],
      }),
    });
    renderAt(<ListCardsPage />, "/cards");

    await screen.findByText("Total 1 cards found");

    expect(document.querySelector(".question img")).toBeNull();
    expect(document.querySelector(".question")?.textContent).toContain("<img src=");
  });

  it("asks for the cards of the material in the URL", async () => {
    const fetchMock = stub();
    renderAt(<ListCardsPage />, `/cards?material_id=${MATERIAL_ID}`);

    await screen.findByText("Total 1 cards found");

    const query = requestsTo(fetchMock, CARDS_PATH)[0]?.searchParams;
    expect(query?.get("material_id")).toBe(MATERIAL_ID);
    expect(query?.get("order")).toBe("desc");
    expect(query?.get("page_size")).toBe("20");
    expect(screen.getByLabelText<HTMLInputElement>("Material").value).toBe("War and Peace");
  });

  it("keeps the chosen material when Search is pressed", async () => {
    const fetchMock = stub();
    renderAt(<ListCardsPage />, `/cards?material_id=${MATERIAL_ID}`);
    await screen.findByText("Total 1 cards found");

    fireEvent.click(screen.getByRole("button", { name: "Search" }));

    await waitFor(() => {
      expect(screen.getByLabelText<HTMLInputElement>("Material").value).toBe("War and Peace");
    });
    for (const url of requestsTo(fetchMock, CARDS_PATH)) {
      expect(url.searchParams.get("material_id")).toBe(MATERIAL_ID);
    }
  });

  it("shows only the cards of the note in the URL and the way back to all", async () => {
    const fetchMock = stub();
    renderAt(<ListCardsPage />, `/cards/?note_id=${NOTE_ID}`);
    await screen.findByText("Total 1 cards found");

    expect(requestsTo(fetchMock, CARDS_PATH)[0]?.searchParams.get("note_id")).toBe(NOTE_ID);
    expect(screen.getByRole("link", { name: NOTE_ID }).getAttribute("href")).toBe(
      `/notes/${NOTE_ID}`,
    );

    fireEvent.click(screen.getByRole("button", { name: "Search" }));
    expect(screen.getByRole("link", { name: NOTE_ID })).toBeTruthy();

    fireEvent.click(screen.getByRole("link", { name: "Show all cards" }));

    await waitFor(() => {
      expect(requestsTo(fetchMock, CARDS_PATH).at(-1)?.searchParams.has("note_id")).toBe(false);
    });
    expect(screen.queryByRole("link", { name: NOTE_ID })).toBeNull();
  });

  it("starts from the first page when the filter by the note is dropped", async () => {
    const fetchMock = stub({ body: page({ next_token: "page-2", total_count: 21 }) });
    renderAt(<ListCardsPage />, `/cards/?note_id=${NOTE_ID}`);
    await screen.findByText("Total 21 cards found");
    fireEvent.click(screen.getAllByRole("button", { name: "Next »" })[0]!);
    await waitFor(() => {
      expect(requestsTo(fetchMock, CARDS_PATH).at(-1)?.searchParams.get("next_token")).toBe(
        "page-2",
      );
    });

    fireEvent.click(screen.getByRole("link", { name: "Show all cards" }));

    await waitFor(() => {
      expect(requestsTo(fetchMock, CARDS_PATH).at(-1)?.searchParams.has("note_id")).toBe(false);
    });
    const unfiltered = requestsTo(fetchMock, CARDS_PATH).filter(
      (url) => !url.searchParams.has("note_id"),
    );
    expect(unfiltered.map((url) => url.searchParams.get("next_token"))).toEqual([null]);
  });

  it("leaves the note when another material is chosen", async () => {
    const fetchMock = stub();
    renderAt(<ListCardsPage />, `/cards/?note_id=${NOTE_ID}`);
    await screen.findByText("Total 1 cards found");

    const material = screen.getByLabelText("Material");
    fireEvent.focus(material);
    fireEvent.change(material, { target: { value: "War" } });
    fireEvent.click(await screen.findByRole("option", { name: "War and Peace" }));

    await waitFor(() => {
      const query = requestsTo(fetchMock, CARDS_PATH).at(-1)?.searchParams;
      expect([query?.get("material_id"), query?.get("note_id")]).toEqual([MATERIAL_ID, null]);
    });
  });

  it("loads the next page with the token of the current one", async () => {
    const fetchMock = stub((request) => {
      const token = new URL(request.url).searchParams.get("next_token");
      return token === "page-2"
        ? { body: page({ items: [card({ question: "Second page" })], total_count: 21 }) }
        : { body: page({ next_token: "page-2", total_count: 21 }) };
    });
    renderAt(<ListCardsPage />, "/cards");
    await screen.findByText("Total 21 cards found");

    fireEvent.click(screen.getAllByRole("button", { name: "Next »" })[0]!);

    expect(await screen.findByText("Second page")).toBeTruthy();
    expect(
      requestsTo(fetchMock, CARDS_PATH).map((url) => url.searchParams.get("next_token")),
    ).toEqual([null, "page-2"]);
  });

  it("shows why the cards did not load", async () => {
    stub({ status: 400, body: { detail: "Invalid nextToken" } });
    renderAt(<ListCardsPage />, "/cards");

    expect((await screen.findByRole("alert")).textContent).toBe("Invalid nextToken");
    expect(screen.queryByText(/cards found/)).toBeNull();
  });

  it("still lists the cards when the material titles did not load", async () => {
    stubApi({
      [CARDS_PATH]: { body: page() },
      [TITLES_PATH]: { status: 500, body: { detail: "Database error" } },
    });
    renderAt(<ListCardsPage />, "/cards");

    expect(await screen.findByText("Total 1 cards found")).toBeTruthy();
    expect((await screen.findByRole("alert")).textContent).toBe(
      "Failed to load materials: Database error",
    );
  });
});
