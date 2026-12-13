// @vitest-environment jsdom
import { cleanup, fireEvent, screen, waitFor } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";

import { renderPage } from "../test/tagInput";
import { chooseTheme } from "../test/theme";
import { NetworkIframe } from "./NetworkIframe";

vi.mock("../api/client", async (importOriginal) => {
  const actual = await importOriginal<typeof import("../api/client")>();
  const { default: createClient } = await import("openapi-fetch");
  return {
    ...actual,
    api: createClient<import("../api/schema").paths>({
      baseUrl: "http://localhost",
      fetch: (request) => globalThis.fetch(request),
    }),
  };
});

const NOTE_ID = "018e9dbe-1d3d-7a5a-b437-9bfa65171b42";
const GRAPH_HTML = "<html><body><script>draw()</script></body></html>";

function html(status: number, body: string): Response {
  return new Response(body, { status, headers: { "Content-Type": "text/html" } });
}

afterEach(() => {
  chooseTheme("system");
  cleanup();
  vi.unstubAllGlobals();
});

describe("NetworkIframe", () => {
  it("frames the fetched graph in a sandbox without same-origin access", async () => {
    const fetchMock = vi.fn(async (_request: Request) => html(200, GRAPH_HTML));
    vi.stubGlobal("fetch", fetchMock);

    renderPage(<NetworkIframe noteId={NOTE_ID} title="Note links network" />, "/");

    const frame = await screen.findByTitle<HTMLIFrameElement>("Note links network");
    expect(frame.getAttribute("srcdoc")).toBe(GRAPH_HTML);
    expect(frame.getAttribute("sandbox")).toBe("allow-scripts");
    expect(frame.hasAttribute("src")).toBe(false);
    const url = new URL(fetchMock.mock.calls[0]![0].url);
    expect(`${url.pathname}${url.search}`).toBe(
      `/api/v1/notes/links-network?note_id=${NOTE_ID}&theme=light`,
    );
  });

  it("asks for the graph in the chosen theme and redraws it in place on a switch", async () => {
    const fetchMock = vi.fn(async (request: Request) =>
      html(200, new URL(request.url).searchParams.get("theme") ?? ""),
    );
    vi.stubGlobal("fetch", fetchMock);
    renderPage(<NetworkIframe noteId={NOTE_ID} />, "/");
    expect((await screen.findByTitle("Networks graph")).getAttribute("srcdoc")).toBe("light");

    chooseTheme("dark");

    expect(screen.queryByText("Loading network graph…")).toBeNull();
    await waitFor(() => {
      expect(screen.getByTitle("Networks graph").getAttribute("srcdoc")).toBe("dark");
    });
  });

  it("shows the loading state before the graph arrives", () => {
    vi.stubGlobal(
      "fetch",
      vi.fn(() => new Promise(() => {})),
    );

    renderPage(<NetworkIframe noteId={NOTE_ID} />, "/");

    expect(screen.getByText("Loading network graph…")).toBeTruthy();
  });

  it("shows the failure and loads the graph on retry", async () => {
    const replies = [
      new Response(JSON.stringify({ detail: "Database error" }), {
        status: 500,
        headers: { "Content-Type": "application/json" },
      }),
      html(200, GRAPH_HTML),
    ];
    vi.stubGlobal(
      "fetch",
      vi.fn(async () => replies.shift()),
    );
    renderPage(<NetworkIframe noteId={NOTE_ID} />, "/");

    expect((await screen.findByRole("alert")).textContent).toBe(
      "Failed to load network graph for note: Database error",
    );
    expect(screen.queryByTitle("Networks graph")).toBeNull();

    fireEvent.click(screen.getByRole("button", { name: "Retry" }));

    const frame = await screen.findByTitle("Networks graph");
    expect(frame.getAttribute("srcdoc")).toBe(GRAPH_HTML);
  });
});
