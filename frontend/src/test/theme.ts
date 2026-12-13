import { act, renderHook } from "@testing-library/react";

import { type ThemePreference, useThemePreference } from "../theme/themePreference";

/** Switches the theme the way the settings page does; pass "system" in a cleanup to undo it. */
export function chooseTheme(theme: ThemePreference): void {
  const { result, unmount } = renderHook(() => useThemePreference());
  act(() => {
    result.current[1](theme);
  });
  unmount();
}
