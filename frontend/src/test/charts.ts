import { vi } from "vitest";

class NoopResizeObserver {
  observe(): void {}
  unobserve(): void {}
  disconnect(): void {}
}

/** jsdom has no `ResizeObserver`; the charts then keep their fallback width. */
export function stubResizeObserver(): void {
  vi.stubGlobal("ResizeObserver", NoopResizeObserver);
}

export function numberAttribute(element: Element, name: string): number {
  return Number(element.getAttribute(name));
}
