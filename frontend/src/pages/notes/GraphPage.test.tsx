// @vitest-environment jsdom
import { cleanup, screen } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";

import { renderPage } from "../../test/tagInput";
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

    const frame = (await screen.findByTitle("Notes graph")) as HTMLIFrameElement;
    expect(frame.getAttribute("srcdoc")).toBe(GRAPH_HTML);
    expect(frame.getAttribute("sandbox")).toBe("allow-scripts");
  });
});
