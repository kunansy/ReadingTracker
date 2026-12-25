/** Moves the focus to the page when the element that held it is gone. */
export function focusMain(): void {
  document.querySelector<HTMLElement>("main")?.focus({ preventScroll: true });
}
