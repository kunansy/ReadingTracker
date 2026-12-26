import { type RefObject, useEffect } from "react";

const TAB_STOP = { tabindex: "0", role: "group", "aria-label": "Formula" };
// WebKit takes a wide hat or a brace for a few pixels narrower than it is.
const MAX_WIDTH_ERROR = 4;

function updateTabStop(formula: Element): void {
  const isScrolled = formula.scrollWidth - formula.clientWidth > MAX_WIDTH_ERROR;
  for (const [name, value] of Object.entries(TAB_STOP)) {
    if (isScrolled) {
      formula.setAttribute(name, value);
    } else {
      formula.removeAttribute(name);
    }
  }
}

/** Lets the arrow keys scroll a formula wider than its note; the other ones take no focus. */
export function useFormulaTabStops(
  ref: RefObject<HTMLElement | null>,
  html: string,
  isDisabled = false,
): void {
  useEffect(() => {
    const formulas = ref.current?.querySelectorAll(".formula:has(math)");
    if (isDisabled || !formulas?.length) {
      return;
    }
    const observer = new ResizeObserver((entries) => {
      entries.forEach(({ target }) => {
        updateTabStop(target);
      });
    });
    formulas.forEach((formula) => {
      observer.observe(formula);
    });
    return () => {
      observer.disconnect();
    };
  }, [ref, html, isDisabled]);
}
