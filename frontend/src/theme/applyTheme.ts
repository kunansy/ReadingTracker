import type { ResolvedTheme, ThemePreference } from "./themePreference";

/** Mirrors `--color-header-surface`: the browser chrome blends into the header. */
export const HEADER_COLORS: Readonly<Record<ResolvedTheme, string>> = {
  light: "#000000",
  dark: "#1c1f22",
};

function isResolvedTheme(value: string | undefined): value is ResolvedTheme {
  return value === "light" || value === "dark";
}

/**
 * Without `data-theme` the stylesheet follows the system setting on its own, so "system"
 * removes the attribute instead of resolving it here.
 */
export function applyTheme(doc: Document, preference: ThemePreference): void {
  if (preference === "system") {
    doc.documentElement.removeAttribute("data-theme");
  } else {
    doc.documentElement.setAttribute("data-theme", preference);
  }

  doc.querySelectorAll<HTMLMetaElement>('meta[name="theme-color"]').forEach((meta) => {
    const scheme = meta.dataset.scheme;
    if (isResolvedTheme(scheme)) {
      meta.content = HEADER_COLORS[preference === "system" ? scheme : preference];
    }
  });
}
