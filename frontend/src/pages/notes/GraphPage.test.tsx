import { cleanup, fireEvent, screen, waitFor, within } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";

import { renderAt, requestsTo, stubApi } from "../../test/api";
import { drawn, graphNode } from "../../test/noteGraph";
import { chooseTheme } from "../../test/theme";
import { GraphPage } from "./GraphPage";

vi.mock("cytoscape", async (importOriginal) => {
  const { withoutCanvas } = await import("../../test/noteGraph");
  return withoutCanvas(importOriginal);
});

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

const GRAPH_PATH = "/api/v1/notes/graph";
const MATERIAL_ID = "2d3fc59d-5313-4615-9290-e8668abe2fc1";
const OTHER_MATERIAL_ID = "3d3fc59d-5313-4615-9290-e8668abe2fc1";
const TITLES = { [MATERIAL_ID]: "SICP", [OTHER_MATERIAL_ID]: "Clean code" };

function reply(noteIds: string[], materialId: string | null = null) {
  return {
    body: {
      graph: { nodes: noteIds.map((note_id) => graphNode({ note_id })), edges: [] },
      titles: TITLES,
      material_id: materialId,
    },
  };
}

async function shownNotes(): Promise<(string | null)[]> {
  const list = await screen.findByRole("list", { name: "Notes of the graph" });
  return within(list)
    .getAllByRole("link")
    .map((link) => link.getAttribute("href"));
}

afterEach(() => {
  chooseTheme("system");
  cleanup();
  drawn.length = 0;
  vi.unstubAllGlobals();
});

describe("GraphPage", () => {
  it("draws the notes of all materials", async () => {
    const fetchMock = stubApi({ [GRAPH_PATH]: reply(["1", "2"]) });

    renderAt(<GraphPage />, "/");

    expect(await screen.findByRole("group", { name: "Notes graph" })).toBeTruthy();
    expect(await shownNotes()).toEqual(["/notes/1", "/notes/2"]);
    expect(requestsTo(fetchMock, GRAPH_PATH).map((url) => url.search)).toEqual([""]);
  });

  it("draws the notes of the chosen material and of all materials again", async () => {
    const fetchMock = stubApi({
      [GRAPH_PATH]: (request) => {
        const materialId = new URL(request.url).searchParams.get("material_id");
        return materialId === null ? reply(["1", "2"]) : reply(["2"], materialId);
      },
    });
    renderAt(<GraphPage />, "/");
    const input = await screen.findByRole("combobox", { name: "Material" });
    const options = Array.from(document.querySelectorAll("#books option"));
    expect(options.map((option) => option.textContent)).toEqual(["«Clean code»", "«SICP»"]);

    fireEvent.change(input, { target: { value: MATERIAL_ID } });
    fireEvent.click(screen.getByRole("button", { name: "Search" }));

    await waitFor(async () => expect(await shownNotes()).toEqual(["/notes/2"]));
    const chosen = screen.getByRole<HTMLInputElement>("combobox", { name: "Material" });
    expect(chosen.value).toBe(MATERIAL_ID);

    fireEvent.change(chosen, { target: { value: " " } });
    fireEvent.click(screen.getByRole("button", { name: "Search" }));

    await waitFor(async () => expect(await shownNotes()).toHaveLength(2));
    expect(requestsTo(fetchMock, GRAPH_PATH)[1]?.search).toBe(`?material_id=${MATERIAL_ID}`);
  });

  it("keeps the graph on a switch of the theme and asks for nothing", async () => {
    const fetchMock = stubApi({ [GRAPH_PATH]: reply(["1"]) });
    renderAt(<GraphPage />, "/");
    await waitFor(() => expect(drawn).toHaveLength(1));

    chooseTheme("dark");
    await new Promise((resolve) => setTimeout(resolve, 20));

    expect(fetchMock).toHaveBeenCalledOnce();
    expect(drawn).toHaveLength(1);
    expect(drawn[0]?.destroyed()).toBe(false);
  });

  it("shows the failure and draws the graph on retry", async () => {
    const replies = [{ status: 500, body: { detail: "Database error" } }, reply(["1"])];
    stubApi({ [GRAPH_PATH]: () => replies.shift()! });
    renderAt(<GraphPage />, "/");
    expect((await screen.findByRole("alert")).textContent).toBe("Database error");

    fireEvent.click(screen.getByRole("button", { name: "Retry" }));

    expect(await shownNotes()).toEqual(["/notes/1"]);
  });
});
