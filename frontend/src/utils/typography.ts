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
const INDEX_TAIL = '.,;:!?»…"';
const ENTITY = /&#?\w+;/y;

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

/** The place after the index: the punctuation and the unpaired brackets at its end are not of it. */
function findIndexEnd(text: string, start: number): number {
  let end = start;
  let openBrackets = 0;
  for (let at = start; at < text.length; at += 1) {
    const char = text.charAt(at);
    ENTITY.lastIndex = at;
    // The semicolon of an entity is not a punctuation.
    if (ENTITY.test(text)) {
      end = ENTITY.lastIndex;
      at = end - 1;
      continue;
    }
    if (char === ")" && openBrackets === 0) {
      continue;
    }
    if (char === "(") {
      openBrackets += 1;
    } else if (char === ")") {
      openBrackets -= 1;
    }
    if (!INDEX_TAIL.includes(char)) {
      end = at + 1;
    }
  }
  return end;
}

/**
 * `x^2` before a space or at the end of its block becomes an upper index; the index is a text
 * token, so it stays escaped.
 */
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
    const start = caret + 1;
    const end = findIndexEnd(part, start);
    const isIndex = caret !== -1 && end > start && (i < last || isBeforeSpace);
    if (!isIndex) {
      pending.push(part);
      continue;
    }
    tokens.push(
      plainText(pending.join("") + part.slice(0, caret)),
      SUP_OPEN,
      plainText(part.slice(start, end)),
      SUP_CLOSE,
    );
    pending = [part.slice(end)];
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

function typesetInline(tokens: Token[]): Token[] {
  const paired = pairQuotes(flatten(tokens));
  const quoted = paired.size === 0 ? tokens : curlQuotes(tokens, paired);
  return replaceInText(quoted, true);
}

const typesetCell = (cell: Tokens.TableCell): Tokens.TableCell => ({
  ...cell,
  tokens: typesetInline(cell.tokens),
});

function typesetBlock(token: MarkedToken): Token {
  switch (token.type) {
    case "paragraph":
    case "heading":
      return { ...token, tokens: typesetInline(token.tokens) };
    case "text":
      return { ...token, tokens: typesetInline(token.tokens ?? [token]) };
    case "blockquote":
      return { ...token, tokens: typeset(token.tokens) };
    case "list": {
      const items = token.items.map((item) => ({ ...item, tokens: typeset(item.tokens) }));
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

/**
 * Russian quotes, arrows, dashes, infinity and upper indexes in the text of a lexed note. Code,
 * links, images, formulas and escaped characters keep what was written.
 */
export function typeset(tokens: Token[]): Token[] {
  return tokens.map((token) => typesetBlock(token as MarkedToken));
}
