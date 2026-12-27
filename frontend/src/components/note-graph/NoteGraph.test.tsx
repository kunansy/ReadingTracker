import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { act, cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { MemoryRouter, Route, Routes, useLocation } from "react-router-dom";
import { afterEach, describe, expect, it, vi } from "vitest";

import type { NotesGraph } from "../../api/schema";
import { drawn, graphNode } from "../../test/noteGraph";
import { chooseTheme } from "../../test/theme";
import { NoteGraph } from "./NoteGraph";

vi.mock("cytoscape", async (importOriginal) => {
  const { withoutCanvas } = await import("../../test/noteGraph");
  return withoutCanvas(importOriginal);
});

const HOSTILE = [
  '<img src=x onerror="window.hacked = true">',
  "<script>window.hacked = true</script>",
  '<b onclick="window.hacked = true">raw</b>',
  "[a link](javascript:alert(1))",
  "**bold**",
].join("\n\n");

const GRAPH: NotesGraph = {
  nodes: [
    graphNode({ note_id: "root", content: HOSTILE, note_number: 7, links_count: 1 }),
    graphNode({ note_id: "child", is_focus: true }),
    graphNode({
      note_id: "far",
      material_id: "other",
      material_title: "Чистая архитектура",
      is_other_material: true,
    }),
  ],
  edges: [{ source: "child", target: "root" }],
};

function Location() {
  return <p data-testid="location">{useLocation().pathname}</p>;
}

function page(graph: NotesGraph) {
  return (
    <Routes>
      <Route path="/" element={<NoteGraph graph={graph} title="Notes graph" />} />
      <Route path="*" element={<Location />} />
    </Routes>
  );
}

function renderGraph(graph = GRAPH) {
  const queryClient = new QueryClient();
  const wrap = (shown: NotesGraph) => (
    <MemoryRouter>
      <QueryClientProvider client={queryClient}>{page(shown)}</QueryClientProvider>
    </MemoryRouter>
  );
  const { container, rerender, unmount } = render(wrap(graph));
  return { container, unmount, show: (next: NotesGraph) => rerender(wrap(next)) };
}

async function drawnGraph() {
  await waitFor(() => expect(screen.queryByText("Drawing the graph…")).toBeNull());
  return drawn.at(-1)!;
}

type Pointer = "mouse" | "touch";

/** What cytoscape tells its listeners after a press on a node, or on the space around them. */
function press(cy: (typeof drawn)[number], noteId: string | null, pointer: Pointer) {
  const target = noteId === null ? cy : cy.getElementById(noteId);
  const originalEvent = new Event(pointer === "mouse" ? "mouseup" : "touchend");
  act(() => {
    target.emit({ type: "tap", originalEvent } as unknown as string);
  });
}

function hover(cy: (typeof drawn)[number], noteId: string, type = "mouseover") {
  act(() => {
    cy.getElementById(noteId).emit(type);
  });
}

function tooltip(container: HTMLElement) {
  return container.querySelector<HTMLElement>(".note-graph__tooltip");
}

function dimmed(cy: (typeof drawn)[number]) {
  return cy.nodes(".is-dimmed").map((node) => node.id());
}

function touch(target: Element, type: string, points: { x: number; y: number }[]) {
  const event = new Event(type, { bubbles: true, cancelable: true });
  Object.assign(event, { touches: points.map(({ x, y }) => ({ clientX: x, clientY: y })) });
  fireEvent(target, event);
  return event;
}

afterEach(() => {
  chooseTheme("system");
  cleanup();
  drawn.length = 0;
  vi.restoreAllMocks();
  vi.unstubAllGlobals();
});

describe("NoteGraph", () => {
  it("draws the notes and their directed links", async () => {
    renderGraph();
    expect(screen.getByRole("status").textContent).toBe("Drawing the graph…");

    const cy = await drawnGraph();

    expect(cy.nodes().map((node) => node.id())).toEqual(["root", "child", "far"]);
    expect(cy.edges().map((edge) => [edge.source().id(), edge.target().id()])).toEqual([
      ["child", "root"],
    ]);
    expect(cy.edges().style("target-arrow-shape")).toBe("triangle");
    expect(screen.getByRole("group", { name: "Notes graph" })).toBeTruthy();
  });

  it("sets the focus and the notes of another material apart", async () => {
    renderGraph();
    const cy = await drawnGraph();
    const width = (noteId: string, name: string) =>
      parseFloat(String(cy.getElementById(noteId).style(name)));

    expect(width("child", "outline-width")).toBeGreaterThan(0);
    expect(width("root", "outline-width")).toBe(0);
    expect(width("far", "border-width")).toBeGreaterThan(0);
    expect(width("root", "border-width")).toBe(0);
    expect(screen.getByText("In a ring: this note")).toBeTruthy();
    expect(screen.getByText("Hollow: a note of another material")).toBeTruthy();
  });

  it("explains no marks the graph does not have", async () => {
    renderGraph({ nodes: [graphNode({ note_id: "1" })], edges: [] });
    await drawnGraph();

    expect(screen.queryByText(/In a ring/)).toBeNull();
    expect(screen.queryByText(/Hollow/)).toBeNull();
  });

  it("says so when there are no notes", () => {
    renderGraph({ nodes: [], edges: [] });

    expect(screen.getByText("No notes to show.")).toBeTruthy();
    expect(drawn).toEqual([]);
  });

  it("names the materials and lights the notes of the picked one", async () => {
    renderGraph();
    const cy = await drawnGraph();
    const legend = within(screen.getByRole("list", { name: "Materials of the graph" }));
    expect(legend.getAllByRole("button").map((button) => button.textContent)).toEqual([
      "SICP2",
      "Чистая архитектура1",
    ]);
    const picked = legend.getByRole("button", { name: /Чистая/ });

    fireEvent.click(picked);
    expect(picked.getAttribute("aria-pressed")).toBe("true");
    expect(dimmed(cy)).toEqual(["root", "child"]);

    fireEvent.click(picked);
    expect(picked.getAttribute("aria-pressed")).toBe("false");
    expect(dimmed(cy)).toEqual([]);
  });

  it("shows the note and lights its neighbours under the mouse", async () => {
    const { container } = renderGraph();
    const cy = await drawnGraph();

    hover(cy, "child");

    expect(tooltip(container)?.textContent).toContain("note child");
    expect(tooltip(container)?.textContent).toContain("SICP · Note 1");
    expect(within(tooltip(container)!).queryByRole("link")).toBeNull();
    expect(dimmed(cy)).toEqual(["far"]);

    hover(cy, "child", "mouseout");

    expect(tooltip(container)).toBeNull();
    expect(dimmed(cy)).toEqual([]);
  });

  it("hides the note when the mouse leaves the frame and shows it again on return", async () => {
    const { container } = renderGraph();
    const cy = await drawnGraph();
    hover(cy, "child");

    act(() => {
      cy.emit("mouseout");
    });
    expect(tooltip(container)).toBeNull();

    hover(cy, "child", "mousemove");
    expect(tooltip(container)?.textContent).toContain("note child");
  });

  it("lets no script and no event handler of a note into the page", async () => {
    const { container } = renderGraph();
    const cy = await drawnGraph();

    hover(cy, "root");

    const shown = tooltip(container)!;
    expect(shown.querySelector("strong")?.textContent).toBe("bold");
    expect(shown.textContent).toContain("<script>window.hacked = true</script>");
    expect(container.querySelector("script, img, b")).toBeNull();
    const attributes = Array.from(container.querySelectorAll("*")).flatMap((element) =>
      element.getAttributeNames().map((name) => `${name}=${element.getAttribute(name) ?? ""}`),
    );
    expect(attributes.filter((attribute) => /^on|javascript:/i.test(attribute))).toEqual([]);
    expect("hacked" in window).toBe(false);
  });

  it("opens the note on a click", async () => {
    renderGraph();
    const cy = await drawnGraph();

    press(cy, null, "mouse");
    expect(screen.queryByTestId("location")).toBeNull();
    press(cy, "root", "mouse");

    expect(screen.getByTestId("location").textContent).toBe("/notes/root");
  });

  it("shows the note on the first tap and opens it on the second", async () => {
    const { container } = renderGraph();
    const cy = await drawnGraph();

    press(cy, "root", "touch");

    const link = within(tooltip(container)!).getByRole("link", { name: "Open the note" });
    expect(link.getAttribute("href")).toBe("/notes/root");
    expect(screen.queryByTestId("location")).toBeNull();

    press(cy, "root", "touch");

    expect(screen.getByTestId("location").textContent).toBe("/notes/root");
  });

  it("goes over to another tapped note and closes on a tap beside the notes", async () => {
    const { container } = renderGraph();
    const cy = await drawnGraph();

    press(cy, "root", "touch");
    press(cy, "child", "touch");
    expect(tooltip(container)?.textContent).toContain("note child");

    press(cy, null, "touch");
    expect(tooltip(container)).toBeNull();
    expect(screen.queryByTestId("location")).toBeNull();
  });

  it("leaves a swipe of one finger to the page and two fingers to the graph", async () => {
    const { container } = renderGraph();
    const cy = await drawnGraph();
    const canvas = container.querySelector(".note-graph__canvas")!;
    // cytoscape listens for the moves on the window.
    const onWindow = vi.fn();
    window.addEventListener("touchmove", onWindow);

    touch(canvas, "touchstart", [{ x: 10, y: 10 }]);
    const swipe = touch(canvas, "touchmove", [{ x: 10, y: 60 }]);
    press(cy, "root", "touch");

    expect(swipe.defaultPrevented).toBe(false);
    expect(onWindow).not.toHaveBeenCalled();
    expect(tooltip(container)).toBeNull();

    touch(canvas, "touchmove", [
      { x: 10, y: 60 },
      { x: 90, y: 60 },
    ]);
    expect(onWindow).toHaveBeenCalledOnce();

    touch(canvas, "touchstart", [{ x: 10, y: 10 }]);
    press(cy, "root", "touch");
    expect(tooltip(container)).not.toBeNull();
    window.removeEventListener("touchmove", onWindow);
  });

  it("offers the notes as one tab stop with the arrows inside", async () => {
    const { container } = renderGraph();
    const cy = await drawnGraph();
    const list = within(screen.getByRole("list", { name: "Notes of the graph" }));
    const links = list.getAllByRole("link");
    expect(links.map((link) => link.textContent)).toEqual([
      "note root... «SICP», 1 linking here",
      "note child... «SICP», 0 linking here, this note",
      "note far... «Чистая архитектура», 0 linking here",
    ]);
    const tabStops = () => links.filter((link) => link.tabIndex === 0);
    expect(tabStops()).toEqual([links[0]]);

    act(() => links[0]!.focus());
    expect(tooltip(container)?.textContent).toContain("bold");
    const steps = [
      ["ArrowDown", 1],
      ["End", 2],
      ["ArrowRight", 2],
      ["ArrowUp", 1],
      ["Home", 0],
      ["ArrowLeft", 0],
      ["a", 0],
      ["ArrowDown", 1],
    ] as const;
    for (const [key, index] of steps) {
      fireEvent.keyDown(document.activeElement!, { key });
      expect(document.activeElement).toBe(links[index]);
    }

    expect(tabStops()).toEqual([links[1]]);
    expect(dimmed(cy)).toEqual(["far"]);
    fireEvent.keyDown(links[1]!, { key: "Escape" });
    expect(tooltip(container)).toBeNull();

    // Enter on a link is a click for the browser.
    fireEvent.click(links[1]!);
    expect(screen.getByTestId("location").textContent).toBe("/notes/child");
  });

  it("zooms with the buttons and fits the graph again", async () => {
    vi.stubGlobal("matchMedia", () => ({ matches: true, addEventListener: vi.fn() }));
    renderGraph();
    const cy = await drawnGraph();
    const fitted = cy.zoom();

    fireEvent.click(screen.getByRole("button", { name: "Zoom out" }));
    expect(cy.zoom()).toBeLessThan(fitted);
    fireEvent.click(screen.getByRole("button", { name: "Zoom in" }));
    fireEvent.click(screen.getByRole("button", { name: "Zoom in" }));
    expect(cy.zoom()).toBeGreaterThan(fitted);
    fireEvent.click(screen.getByRole("button", { name: "Fit the graph" }));

    expect(cy.zoom()).toBeCloseTo(fitted);
  });

  it("keeps the whole graph in a frame that got much smaller", async () => {
    const size = { width: 2000, height: 1000 };
    vi.spyOn(HTMLElement.prototype, "clientWidth", "get").mockImplementation(() => size.width);
    vi.spyOn(HTMLElement.prototype, "clientHeight", "get").mockImplementation(() => size.height);
    renderGraph();
    const cy = await drawnGraph();

    Object.assign(size, { width: 200, height: 160 });
    act(() => {
      cy.resize();
    });

    const { x1, x2, y1, y2 } = cy.elements().renderedBoundingBox();
    expect(Math.min(x1, y1)).toBeGreaterThanOrEqual(0);
    expect(x2).toBeLessThanOrEqual(size.width);
    expect(y2).toBeLessThanOrEqual(size.height);
  });

  it("takes no focus into a tooltip that is not pinned", async () => {
    const { container } = renderGraph();
    const cy = await drawnGraph();

    hover(cy, "root");
    expect(tooltip(container)?.hasAttribute("inert")).toBe(true);

    press(cy, "root", "touch");
    expect(tooltip(container)?.hasAttribute("inert")).toBe(false);
  });

  it("moves at once when the reader asks for less motion", async () => {
    vi.stubGlobal("matchMedia", () => ({ matches: true, addEventListener: vi.fn() }));
    renderGraph();
    const cy = await drawnGraph();
    const animate = vi.spyOn(cy, "animate");

    fireEvent.click(screen.getByRole("button", { name: "Zoom in" }));
    vi.unstubAllGlobals();
    expect(animate).not.toHaveBeenCalled();
    fireEvent.click(screen.getByRole("button", { name: "Zoom in" }));

    expect(animate).toHaveBeenCalledOnce();
  });

  it("restyles on a change of the theme without a new layout", async () => {
    renderGraph();
    const cy = await drawnGraph();
    const before = cy.nodes().map((node) => ({ ...node.position() }));
    const restyle = vi.spyOn(cy, "style");

    chooseTheme("dark");

    expect(restyle).toHaveBeenCalledOnce();
    expect(drawn).toEqual([cy]);
    expect(cy.nodes().map((node) => ({ ...node.position() }))).toEqual(before);
  });

  it("destroys the old graph when the data changes and when the page is left", async () => {
    const { show, unmount } = renderGraph();
    const first = await drawnGraph();
    hover(first, "root");

    show({ nodes: [graphNode({ note_id: "new" })], edges: [] });
    await waitFor(() => expect(drawn).toHaveLength(2));
    const second = await drawnGraph();

    expect(first.destroyed()).toBe(true);
    expect(second.nodes().map((node) => node.id())).toEqual(["new"]);
    unmount();
    expect(second.destroyed()).toBe(true);
  });

  it("does not draw the same data again", async () => {
    const { show } = renderGraph();
    await drawnGraph();

    show(GRAPH);
    await drawnGraph();

    expect(drawn).toHaveLength(1);
  });
});
