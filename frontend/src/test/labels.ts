function hasName(field: Element): boolean {
  if (field.getAttribute("aria-label")?.trim() || field.getAttribute("aria-labelledby")) {
    return true;
  }
  if (field.closest("label") !== null) {
    return true;
  }
  return Array.from(document.querySelectorAll("label")).some(
    (label) => field.id !== "" && label.htmlFor === field.id,
  );
}

/** The form fields on the page that a screen reader would announce without a name. */
export function unlabelledFields(): string[] {
  return Array.from(document.querySelectorAll("input, textarea, select"))
    .filter((field) => !hasName(field))
    .map((field) => field.getAttribute("placeholder") ?? field.outerHTML);
}
