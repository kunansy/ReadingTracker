// @vitest-environment jsdom
import { cleanup, screen, waitFor } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";

import { renderPage } from "../../test/tagInput";
import { chooseTheme } from "../../test/theme";
import { GraphPage } from "./GraphPage";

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

const GRAPH_HTML = "<html><body><script>draw()</script></body></html>";

afterEach(() => {
  chooseTheme("system");
  cleanup();
  vi.unstubAllGlobals();
});

describe("GraphPage", () => {
  it("frames the graph in a sandbox without same-origin access", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn(async () => Response.json({ iframe_srcdoc: GRAPH_HTML, titles: {} })),
    );

    renderPage(<GraphPage />, "/");

    const frame = await screen.findByTitle<HTMLIFrameElement>("Notes graph");
    expect(frame.getAttribute("srcdoc")).toBe(GRAPH_HTML);
    expect(frame.getAttribute("sandbox")).toBe("allow-scripts");
  });

  it("asks for the graph in the chosen theme and redraws it in place on a switch", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn(async (request: Request) =>
        Response.json({
          iframe_srcdoc: new URL(request.url).searchParams.get("theme"),
          titles: {},
        }),
      ),
    );
    renderPage(<GraphPage />, "/");
    expect((await screen.findByTitle("Notes graph")).getAttribute("srcdoc")).toBe("light");

    chooseTheme("dark");

    expect(screen.queryByText("Loading…")).toBeNull();
    await waitFor(() => {
      expect(screen.getByTitle("Notes graph").getAttribute("srcdoc")).toBe("dark");
    });
  });
});
