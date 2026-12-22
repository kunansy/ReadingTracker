import { useEffect } from "react";

import { useMotionPreference } from "./motionPreference";

/** Keeps `data-motion` on the document in step with the stored preference, other tabs included. */
export function MotionSync() {
  const [preference] = useMotionPreference();

  useEffect(() => {
    document.documentElement.setAttribute("data-motion", preference);
  }, [preference]);

  return null;
}
