import { useEffect } from "react";

import { applyTheme } from "./applyTheme";
import { useThemePreference } from "./themePreference";

/** Keeps the document in step with the stored preference, including a change made in another tab. */
export function ThemeSync() {
  const [preference] = useThemePreference();

  useEffect(() => {
    applyTheme(document, preference);
  }, [preference]);

  return null;
}
