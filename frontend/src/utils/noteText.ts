import { parseMarkdown, parseMarkdownAsTyped } from "./parseMarkdown";
import { stripHtml } from "./stripHtml";

/** `10^9` must not become 109. */
const htmlText = (html: string): string => stripHtml(html.replaceAll("<sup>", "^"));

const onOneLine = (text: string): string => text.replace(/\s+/g, " ");

/** The text of a note as the reader sees it, without the markup. */
export const noteText = (src: string): string => htmlText(parseMarkdown(src));

/** `noteText` for an option of a list: it drops line breaks and would glue the words. */
export const noteLine = (src: string): string => onOneLine(noteText(src));

/** The text of a note to search by: without the markup, but with the characters as typed. */
export const noteQuery = (src: string): string => onOneLine(htmlText(parseMarkdownAsTyped(src)));
