const INTERACTIVE = "a, button, form, input, select, textarea, label, summary";

/** Whether the event came from a control, which handles the click itself. */
export function isInteractiveTarget(target: EventTarget | null): boolean {
  return target instanceof Element && target.closest(INTERACTIVE) !== null;
}
