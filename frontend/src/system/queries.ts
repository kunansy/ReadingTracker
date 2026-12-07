export const systemKeys = {
  all: ["system-graphics"],
  summary: ["system-graphics", "summary"],
  graphic: (name: string, params: object = {}) => ["system-graphics", name, params] as const,
} as const;
