import type { MarkedToken, Token, Tokens } from "marked";

const INDEX_TAG = /^<(\/?)(su[bp])>/;

/** Whether the source starts with `<sup>`, `<sub>` or the closing tag of one of them. */
export const startsWithIndexTag = (src: string): boolean => INDEX_TAG.test(src);

/** The places of the index tags that have no pair among the tokens. */
function findUnpaired(tokens: Token[]): ReadonlySet<number> {
  const unpaired = new Set<number>();
  const openers = new Map<string, number[]>();
  for (const [i, token] of tokens.entries()) {
    const tag = token.type === "html" ? INDEX_TAG.exec(String(token.text)) : null;
    if (!tag) {
      continue;
    }
    const [, slash, name = ""] = tag;
    const opened = openers.get(name) ?? [];
    openers.set(name, opened);
    if (!slash) {
      opened.push(i);
    } else if (opened.pop() === undefined) {
      unpaired.add(i);
    }
  }
  for (const opened of openers.values()) {
    opened.forEach((i) => unpaired.add(i));
  }
  return unpaired;
}

const showCell = (cell: Tokens.TableCell): Tokens.TableCell => ({
  ...cell,
  tokens: showUnpairedIndexTags(cell.tokens),
});

function showInside(anyToken: Token): Token {
  const token = anyToken as MarkedToken;
  switch (token.type) {
    case "list": {
      const items = token.items.map((item) => ({
        ...item,
        tokens: showUnpairedIndexTags(item.tokens),
      }));
      return { ...token, items };
    }
    case "table":
      return {
        ...token,
        header: token.header.map(showCell),
        rows: token.rows.map((row) => row.map(showCell)),
      };
    default:
      return "tokens" in token && token.tokens
        ? { ...token, tokens: showUnpairedIndexTags(token.tokens) }
        : token;
  }
}

/**
 * Turns an index tag without a pair in its run of inline tokens into text: the sanitizer would
 * drop it, and the reader would not see what was typed.
 */
export function showUnpairedIndexTags(tokens: Token[]): Token[] {
  const unpaired = findUnpaired(tokens);
  return tokens.map((token, i) =>
    unpaired.has(i) ? { type: "text", raw: token.raw, text: token.raw } : showInside(token),
  );
}
