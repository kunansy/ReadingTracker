/** The languages of `highlightCode`; kept apart from it, so that a name loads no library. */
const CODE_LANGUAGES = ["python", "rust", "cpp", "latex"] as const;
export type CodeLanguage = (typeof CODE_LANGUAGES)[number];

const ALIASES: ReadonlyMap<string, string> = new Map([["c++", "cpp"]]);

/**
 * The language named by the first word after the backticks of a code block. The search puts `**`
 * around the words it has found, here too.
 */
export function findCodeLanguage(info: string | undefined): CodeLanguage | undefined {
  const name = info?.replaceAll("**", "").trim().split(/\s/, 1)[0]?.toLowerCase() ?? "";
  const language = ALIASES.get(name) ?? name;
  return CODE_LANGUAGES.find((known) => known === language);
}
