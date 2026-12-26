// @vitest-environment jsdom
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { cleanup, render, waitFor } from "@testing-library/react";
import type { ReactElement } from "react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { highlightCode } from "../utils/highlightCode";
import { parseMarkdown } from "../utils/parseMarkdown";
import { renderFormula } from "../utils/renderFormula";
import { NoteContent } from "./NoteContent";

vi.mock("../utils/parseMarkdown", { spy: true });

const RICH = "$x^2$\n\n```python\ndef f(): pass\n```";

function renderNote(note: ReactElement, queryClient = new QueryClient()) {
  return render(<QueryClientProvider client={queryClient}>{note}</QueryClientProvider>);
}

beforeEach(() => {
  vi.stubGlobal(
    "ResizeObserver",
    class {
      observe() {}
      disconnect() {}
    },
  );
});

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
  vi.clearAllMocks();
});

describe("NoteContent", () => {
  it("shows the source first, then the formula and the highlighted code", async () => {
    const { container } = renderNote(<NoteContent content={RICH} />);
    expect(container.querySelector(".formula")?.textContent).toBe("$x^2$");

    await waitFor(() => {
      expect(container.querySelector("math msup")).not.toBeNull();
      expect(container.querySelector(".hljs-keyword")?.textContent).toBe("def");
    });
  });

  it("asks for no library and parses once when there is nothing to render", async () => {
    const queryClient = new QueryClient();
    const { rerender } = renderNote(<NoteContent content="$5 and $10, `x`" />, queryClient);
    rerender(
      <QueryClientProvider client={queryClient}>
        <NoteContent content="$5 and $10, `x`" className="answer" />
      </QueryClientProvider>,
    );

    expect(queryClient.isFetching()).toBe(0);
    expect(parseMarkdown).toHaveBeenCalledTimes(1);
  });

  it("uses the loaded libraries in the first render", () => {
    const queryClient = new QueryClient();
    queryClient.setQueryData(["note-renderer", "formula"], () => renderFormula);
    queryClient.setQueryData(["note-renderer", "highlight"], () => highlightCode);

    const { container } = renderNote(<NoteContent content={RICH} />, queryClient);

    expect(container.querySelector("math")).not.toBeNull();
    expect(container.querySelector(".hljs-keyword")).not.toBeNull();
  });

  it("makes a tab stop only of a formula wider than its place", async () => {
    let onResize: ResizeObserverCallback | undefined;
    const observed: Element[] = [];
    class FakeResizeObserver implements ResizeObserver {
      constructor(callback: ResizeObserverCallback) {
        onResize = callback;
      }
      observe(target: Element) {
        observed.push(target);
      }
      unobserve() {}
      disconnect() {}
    }
    vi.stubGlobal("ResizeObserver", FakeResizeObserver);
    renderNote(<NoteContent content="$x$ and $y$" />);
    await waitFor(() => {
      expect(observed).toHaveLength(2);
    });
    const [narrow, wide] = observed as [Element, Element];
    const width = vi.spyOn(wide, "scrollWidth", "get");
    const resizeTo = (scrollWidth: number) => {
      width.mockReturnValue(scrollWidth);
      const entries = observed.map((target) => ({ target }) as ResizeObserverEntry);
      onResize?.(entries, {} as ResizeObserver);
    };

    resizeTo(100);
    expect(wide.getAttribute("tabindex")).toBe("0");
    expect(wide.getAttribute("role")).toBe("group");
    expect(wide.getAttribute("aria-label")).toBe("Formula");
    expect(narrow.hasAttribute("tabindex")).toBe(false);

    resizeTo(0);
    expect(wide.hasAttribute("tabindex")).toBe(false);
  });

  it("observes nothing in a preview", async () => {
    const observer = vi.fn();
    vi.stubGlobal("ResizeObserver", observer);
    const { container } = renderNote(<NoteContent content="$x$" isPreview />);
    await waitFor(() => {
      expect(container.querySelector("math")).not.toBeNull();
    });

    expect(observer).not.toHaveBeenCalled();
  });

  it("is a block with the class of its place", () => {
    const { container } = renderNote(<NoteContent content="text" className="question" />);

    expect(container.firstElementChild?.matches("div.note-content.question")).toBe(true);
  });
});
