import { useState } from "react";

export type PageEnterPhase = "a" | "b";

/**
 * Alternates on every path change. The two phases name two identical keyframes, so the
 * switch restarts the entrance animation of `<main>` without remounting the page.
 */
export function usePageEnterPhase(pathname: string): PageEnterPhase {
  const [entered, setEntered] = useState<{ pathname: string; phase: PageEnterPhase }>({
    pathname,
    phase: "a",
  });

  if (entered.pathname !== pathname) {
    const phase = entered.phase === "a" ? "b" : "a";
    setEntered({ pathname, phase });
    return phase;
  }
  return entered.phase;
}
