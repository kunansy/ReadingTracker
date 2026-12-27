import { cleanup, fireEvent, screen } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";

import { renderAt, requestsTo, stubApi } from "../../test/api";
import { graphNode } from "../../test/noteGraph";
import { NoteLinksGraph } from "./NoteLinksGraph";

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

const NETWORK_PATH = "/api/v1/notes/links-network";
const NOTE_ID = "018e9dbe-1d3d-7a5a-b437-9bfa65171b42";
const GRAPH = {
  nodes: [graphNode({ note_id: NOTE_ID, is_focus: true }), graphNode({ note_id: "2" })],
  edges: [{ source: NOTE_ID, target: "2" }],
};

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

describe("NoteLinksGraph", () => {
  it("draws the notes linked with this one", async () => {
    const fetchMock = stubApi({ [NETWORK_PATH]: { body: GRAPH } });

    renderAt(<NoteLinksGraph noteId={NOTE_ID} />, "/");

    expect(screen.getByText("Loading network graph…")).toBeTruthy();
    expect(await screen.findByRole("group", { name: "Note links network" })).toBeTruthy();
    expect(screen.getByRole("link", { name: /this note$/ }).getAttribute("href")).toBe(
      `/notes/${NOTE_ID}`,
    );
    expect(requestsTo(fetchMock, NETWORK_PATH).map((url) => url.search)).toEqual([
      `?note_id=${NOTE_ID}`,
    ]);
  });

  it("shows the failure and draws the graph on retry", async () => {
    const replies = [{ status: 500, body: { detail: "Database error" } }, { body: GRAPH }];
    stubApi({ [NETWORK_PATH]: () => replies.shift()! });
    renderAt(<NoteLinksGraph noteId={NOTE_ID} />, "/");

    expect((await screen.findByRole("alert")).textContent).toBe(
      "Failed to load network graph for note: Database error",
    );
    expect(screen.queryByRole("group")).toBeNull();

    fireEvent.click(screen.getByRole("button", { name: "Retry" }));

    expect(await screen.findByRole("group", { name: "Note links network" })).toBeTruthy();
  });
});
