/** Moves the focus to the page when the element that held it is gone. */
export function focusMain(): void {
  const main = document.querySelector<HTMLElement>("main");
  if (!main) {
    return;
  }
  main.tabIndex = -1;
  main.focus({ preventScroll: true });
}
