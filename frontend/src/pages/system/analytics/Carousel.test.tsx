// @vitest-environment jsdom
import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { useState } from "react";
import { afterEach, beforeEach, describe, expect, test, vi } from "vitest";

import { Carousel } from "./Carousel";

const SLIDES = [
  { id: "a", title: "First" },
  { id: "b", title: "Second" },
  { id: "c", title: "Third" },
];
const PANEL_WIDTH = 500;
const SETTLE_MS = 120;

interface Observed {
  resize: () => void;
}

function stubBrowser(isMotionReduced = false): Observed[] {
  const observed: Observed[] = [];
  vi.stubGlobal(
    "ResizeObserver",
    class {
      constructor(callback: () => void) {
        observed.push({ resize: callback });
      }
      observe(): void {}
      disconnect(): void {}
    },
  );
  vi.stubGlobal("matchMedia", () => ({ matches: isMotionReduced }));
  return observed;
}

function Harness({ onChange, start = "a" }: { onChange: (id: string) => void; start?: string }) {
  const [activeId, setActiveId] = useState(start);
  return (
    <Carousel
      label="Reading"
      slides={SLIDES}
      activeId={activeId}
      onChange={(id) => {
        onChange(id);
        setActiveId(id);
      }}
    >
      {(slide) => <p>Chart of {slide.title}</p>}
    </Carousel>
  );
}

function renderCarousel(start?: string) {
  const onChange = vi.fn<(id: string) => void>();
  const { container } = render(<Harness onChange={onChange} start={start} />);
  const track = container.querySelector<HTMLDivElement>(".carousel__track");
  if (!track) {
    throw new Error("The carousel has no track");
  }
  return { onChange, track };
}

/** Gives the track a width and a `scrollTo` that moves it, as a browser would. */
function layOut(track: HTMLDivElement) {
  Object.defineProperty(track, "clientWidth", { value: PANEL_WIDTH, configurable: true });
  const scrollTo = vi.fn((options: ScrollToOptions) => {
    track.scrollLeft = options.left ?? 0;
  });
  track.scrollTo = scrollTo as unknown as typeof track.scrollTo;
  return scrollTo;
}

function selectedTab(): string | null {
  return screen.getByRole("tab", { selected: true }).textContent;
}

describe("Carousel", () => {
  beforeEach(() => {
    vi.useFakeTimers({ toFake: ["setTimeout", "clearTimeout"] });
  });
  afterEach(() => {
    cleanup();
    vi.useRealTimers();
    vi.unstubAllGlobals();
  });

  test("renders the active slide only: the others stay placeholders", () => {
    stubBrowser();
    renderCarousel("b");

    expect(screen.getByText("Chart of Second")).toBeTruthy();
    expect(screen.queryByText("Chart of First")).toBeNull();
    expect(screen.queryByText("Chart of Third")).toBeNull();

    const panels = screen.getAllByRole("tabpanel", { hidden: true });
    expect(panels.map((panel) => panel.hasAttribute("inert"))).toEqual([true, false, true]);
    expect(screen.getByRole("heading", { level: 3 }).textContent).toBe("Second");
  });

  test("an unknown slide falls back to the first one", () => {
    stubBrowser();
    renderCarousel("nope");

    expect(selectedTab()).toBe("First");
  });

  test("the arrows flip the slides and wrap around", () => {
    stubBrowser();
    const { onChange } = renderCarousel();

    fireEvent.click(screen.getByRole("button", { name: "Next chart" }));
    expect(screen.getByText("Chart of Second")).toBeTruthy();

    fireEvent.click(screen.getByRole("button", { name: "Previous chart" }));
    fireEvent.click(screen.getByRole("button", { name: "Previous chart" }));
    expect(screen.getByText("Chart of Third")).toBeTruthy();

    fireEvent.click(screen.getByRole("button", { name: "Next chart" }));
    expect(onChange.mock.calls.map(([id]) => id)).toEqual(["b", "a", "c", "a"]);
  });

  test("a tab opens its slide", () => {
    stubBrowser();
    renderCarousel();

    fireEvent.click(screen.getByRole("tab", { name: "Third" }));

    expect(selectedTab()).toBe("Third");
    expect(screen.getByText("Chart of Third")).toBeTruthy();
  });

  test("the arrow keys move between the tabs and the focus follows", () => {
    stubBrowser();
    renderCarousel();
    const press = (key: string) =>
      fireEvent.keyDown(screen.getByRole("tab", { selected: true }), { key });

    press("ArrowRight");
    expect(selectedTab()).toBe("Second");
    expect(document.activeElement?.textContent).toBe("Second");

    press("End");
    expect(selectedTab()).toBe("Third");

    press("ArrowRight");
    expect(selectedTab()).toBe("First");

    press("ArrowLeft");
    expect(selectedTab()).toBe("Third");

    press("Home");
    expect(selectedTab()).toBe("First");

    press("Enter");
    expect(selectedTab()).toBe("First");
  });

  test.each([
    { key: "ArrowLeft", altKey: true },
    { key: "ArrowRight", metaKey: true },
    { key: "End", ctrlKey: true },
  ])("$key with a modifier is left to the browser", (init) => {
    stubBrowser();
    renderCarousel();

    const isNotPrevented = fireEvent.keyDown(screen.getByRole("tab", { selected: true }), init);

    expect(isNotPrevented).toBe(true);
    expect(selectedTab()).toBe("First");
  });

  test("only the selected tab is in the tab order", () => {
    stubBrowser();
    renderCarousel("b");

    expect(screen.getAllByRole("tab").map((tab) => tab.tabIndex)).toEqual([-1, 0, -1]);
  });

  test("flipping scrolls the track to the slide, smoothly", () => {
    stubBrowser();
    const { track } = renderCarousel();
    const scrollTo = layOut(track);

    fireEvent.click(screen.getByRole("button", { name: "Next chart" }));

    expect(scrollTo).toHaveBeenCalledWith({ left: PANEL_WIDTH, behavior: "smooth" });
  });

  test("flipping jumps without animation when motion is reduced", () => {
    stubBrowser(true);
    const { track } = renderCarousel();
    const scrollTo = layOut(track);

    fireEvent.click(screen.getByRole("tab", { name: "Third" }));

    expect(scrollTo).toHaveBeenCalledWith({ left: 2 * PANEL_WIDTH, behavior: "auto" });
  });

  test("a resize puts the track back on the active slide", () => {
    const observed = stubBrowser();
    const { track } = renderCarousel("b");
    const scrollTo = layOut(track);

    observed.at(-1)?.resize();
    expect(scrollTo).toHaveBeenCalledWith({ left: PANEL_WIDTH, behavior: "auto" });

    scrollTo.mockClear();
    observed.at(-1)?.resize();
    expect(scrollTo).not.toHaveBeenCalled();
  });

  test("a swipe makes the slide it settles on the active one", () => {
    stubBrowser();
    const { onChange, track } = renderCarousel();
    layOut(track);

    fireEvent.touchStart(track);
    track.scrollLeft = 2 * PANEL_WIDTH - 20;
    fireEvent.scroll(track);
    vi.advanceTimersByTime(SETTLE_MS - 1);
    expect(onChange).not.toHaveBeenCalled();
    fireEvent.scroll(track);
    vi.advanceTimersByTime(SETTLE_MS);

    expect(onChange).toHaveBeenCalledExactlyOnceWith("c");
  });

  test("a swipe that settles on the same slide changes nothing", () => {
    stubBrowser();
    const { onChange, track } = renderCarousel();
    const scrollTo = layOut(track);

    fireEvent.wheel(track);
    track.scrollLeft = 30;
    fireEvent.scroll(track);
    vi.advanceTimersByTime(SETTLE_MS);

    expect(onChange).not.toHaveBeenCalled();
    expect(scrollTo).not.toHaveBeenCalled();
  });

  test("a move of the track nobody swiped is undone", () => {
    stubBrowser();
    const { onChange, track } = renderCarousel("b");
    const scrollTo = layOut(track);

    track.scrollLeft = 0;
    fireEvent.scroll(track);
    vi.advanceTimersByTime(SETTLE_MS);

    expect(onChange).not.toHaveBeenCalled();
    expect(scrollTo).toHaveBeenCalledWith({ left: PANEL_WIDTH, behavior: "auto" });
  });

  test("a track without a width is left alone", () => {
    stubBrowser();
    const { onChange, track } = renderCarousel();

    fireEvent.touchStart(track);
    fireEvent.scroll(track);
    vi.advanceTimersByTime(SETTLE_MS);

    expect(onChange).not.toHaveBeenCalled();
  });
});
