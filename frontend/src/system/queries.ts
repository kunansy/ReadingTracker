import type { ResolvedTheme } from "../theme/themePreference";

export const systemKeys = {
  all: ["system-graphics"],
  summary: ["system-graphics", "summary"],
  graphic: (name: string, params: object, theme: ResolvedTheme) =>
    ["system-graphics", name, params, theme] as const,
} as const;
