import { useLayoutEffect, useRef, useState, type RefObject } from "react";

/** Width used until the element is measured, and where nothing measures (tests). */
export const FALLBACK_WIDTH = 640;

/** The content width of an element, followed as it resizes. */
export function useElementWidth<T extends HTMLElement>(): [RefObject<T | null>, number] {
  const ref = useRef<T | null>(null);
  const [width, setWidth] = useState(FALLBACK_WIDTH);

  // Measured before the first paint: a chart drawn at the fallback width would spill over a phone.
  useLayoutEffect(() => {
    const element = ref.current;
    if (!element) {
      return;
    }
    const update = () => {
      const measured = element.clientWidth;
      if (measured > 0) {
        setWidth(measured);
      }
    };
    update();

    const observer = new ResizeObserver(update);
    observer.observe(element);
    return () => observer.disconnect();
  }, []);

  return [ref, width];
}
