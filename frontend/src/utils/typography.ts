import type { MarkedToken, Token, Tokens } from "marked";

const QUOTE = '"';
const SYMBOLS: ReadonlyMap<string, string> = new Map([
  ["->", "→"],
  ["<-", "←"],
  ["<->", "↔"],
  ["--", "—"],
  ["–", "—"],
]);
const INFINITY = /\\inf(?!\p{L})/gu;
const SPACES = /(\s+)/;
const WORD = /[\p{L}\p{N}]/u;

const SUP_OPEN = { type: "html", raw: "", text: "<sup>" };
const SUP_CLOSE = { type: "html", raw: "", text: "</sup>" };

const plainText = (text: string): Token => ({ type: "text", raw: text, text });

/** Stands in the text of a block for a token whose text is not touched. */
const OPAQUE = "x";

function flatten(tokens: Token[]): string {
  return tokens
    .map((anyToken) => {
      const token = anyToken as MarkedToken;
      switch (token.type) {
        case "text":
          return token.text;
        case "strong":
        case "em":
        case "del":
          return flatten(token.tokens);
        case "br":
          return "\n";
        case "html":
        case "checkbox":
          return "";
        default:
          return OPAQUE;
      }
    })
    .join("");
}

/** The paired quotes by their place in the text. An inch mark opens nothing: it follows a digit. */
function pairQuotes(text: string): ReadonlyMap<number, string> {
  const paired = new Map<number, string>();
  const openers: number[] = [];
  for (let at = text.indexOf(QUOTE); at !== -1; at = text.indexOf(QUOTE, at + 1)) {
    const before = text.charAt(at - 1);
    const after = text.charAt(at + 1);
    const canOpen = !WORD.test(before) && /\S/.test(after);
    const canClose = /\S/.test(before) && !(canOpen && WORD.test(after));
    const opener = canClose ? openers.pop() : undefined;
    if (opener !== undefined) {
      paired.set(opener, "«").set(at, "»");
    } else if (canOpen) {
      openers.push(at);
    }
  }
  return paired;
}

/** `start` is the place of the tokens in the flat text of their block. */
function curlQuotes(tokens: Token[], paired: ReadonlyMap<number, string>, start = 0): Token[] {
  const result: Token[] = [];
  let at = start;
  for (const anyToken of tokens) {
    const token = anyToken as MarkedToken;
    const from = at;
    at += flatten([token]).length;
    switch (token.type) {
      case "text": {
        const text = token.text.replace(/"/g, (quote, i: number) => paired.get(from + i) ?? quote);
        result.push({ ...token, text });
        break;
      }
      case "strong":
      case "em":
      case "del":
        result.push({ ...token, tokens: curlQuotes(token.tokens, paired, from) });
        break;
      default:
        result.push(token);
    }
  }
  return result;
}

function replaceSymbols(text: string): string {
  const words = text.replace(INFINITY, "∞").split(" ");
  const last = words.length - 1;
  return words.map((word, i) => (i > 0 && i < last ? (SYMBOLS.get(word) ?? word) : word)).join(" ");
}

/** `x^2` before a space becomes an upper index; the index is a text token, so it stays escaped. */
function raiseIndexes(text: string, isBeforeSpace: boolean): Token[] {
  if (!text.includes("^")) {
    return [plainText(text)];
  }
  const parts = text.split(SPACES);
  const last = parts.length - 1;
  const tokens: Token[] = [];
  let pending: string[] = [];
  for (const [i, part] of parts.entries()) {
    const caret = part.indexOf("^", 1);
    const isIndex = caret !== -1 && caret < part.length - 1 && (i < last || isBeforeSpace);
    if (!isIndex) {
      pending.push(part);
      continue;
    }
    tokens.push(
      plainText(pending.join("") + part.slice(0, caret)),
      SUP_OPEN,
      plainText(part.slice(caret + 1)),
      SUP_CLOSE,
    );
    pending = [];
  }
  return [...tokens, plainText(pending.join(""))];
}

function startsWithSpace(token: Token): boolean {
  return token.type === "br" || (token.type === "text" && /^\s/.test(token.raw));
}

function replaceInText(tokens: Token[], isBeforeSpace: boolean): Token[] {
  return tokens.flatMap((anyToken, i): Token[] => {
    const token = anyToken as MarkedToken;
    const next = tokens[i + 1];
    const isNextSpace = next ? startsWithSpace(next) : isBeforeSpace;
    switch (token.type) {
      case "text":
        return raiseIndexes(replaceSymbols(token.text), isNextSpace);
      case "strong":
      case "em":
      case "del":
        return [{ ...token, tokens: replaceInText(token.tokens, isNextSpace) }];
      default:
        return [token];
    }
  });
}

function typesetInline(tokens: Token[], isBeforeSpace: boolean): Token[] {
  const paired = pairQuotes(flatten(tokens));
  const quoted = paired.size === 0 ? tokens : curlQuotes(tokens, paired);
  return replaceInText(quoted, isBeforeSpace);
}

const typesetCell = (cell: Tokens.TableCell): Tokens.TableCell => ({
  ...cell,
  tokens: typesetInline(cell.tokens, true),
});

function typesetBlock(token: MarkedToken, isBeforeSpace: boolean): Token {
  switch (token.type) {
    case "paragraph":
    case "heading":
      return { ...token, tokens: typesetInline(token.tokens, isBeforeSpace) };
    case "text":
      return { ...token, tokens: typesetInline(token.tokens ?? [token], isBeforeSpace) };
    case "blockquote":
      return { ...token, tokens: typesetBlocks(token.tokens, isBeforeSpace) };
    case "list": {
      const last = token.items.length - 1;
      const items = token.items.map((item, i) => ({
        ...item,
        tokens: typesetBlocks(item.tokens, isBeforeSpace || i < last),
      }));
      return { ...token, items };
    }
    case "table":
      return {
        ...token,
        header: token.header.map(typesetCell),
        rows: token.rows.map((row) => row.map(typesetCell)),
      };
    default:
      return token;
  }
}

function typesetBlocks(tokens: Token[], isBeforeSpace: boolean): Token[] {
  const last = tokens.length - 1;
  return tokens.map((token, i) => typesetBlock(token as MarkedToken, isBeforeSpace || i < last));
}

/**
 * Russian quotes, arrows, dashes, infinity and upper indexes in the text of a lexed note. Code,
 * links, images, formulas and escaped characters keep what was written.
 */
export const typeset = (tokens: Token[]): Token[] => typesetBlocks(tokens, false);
