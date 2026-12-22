import type { ReactElement } from "react";

import { Toaster, ToasterProvider } from "../motion/Toaster";

export const AWARD_PATH = "/api/v1/system/achievements/award";

/** A page on its own drops its toasts: this shows them. */
export function withToaster(page: ReactElement): ReactElement {
  return (
    <ToasterProvider>
      {page}
      <Toaster />
    </ToasterProvider>
  );
}

/** The message of every toast on the screen, each followed by its detail when it has one. */
export function toastLines(): (string | null)[] {
  return [...document.querySelectorAll(".toast p")].map((line) => line.textContent);
}
