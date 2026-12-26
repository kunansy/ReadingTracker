import { parseMarkdown, parseMarkdownAsTyped } from "./parseMarkdown";
import { stripHtml } from "./stripHtml";

/** The text of rendered HTML; an upper index keeps a ^, so that 10<sup>9</sup> is not read as 109. */
const htmlText = (html: string): string => stripHtml(html.replaceAll("<sup>", "^"));

const onOneLine = (text: string): string => text.replace(/\s+/g, " ");

/** The text of a note as the reader sees it, without the markup. */
export const noteText = (src: string): string => htmlText(parseMarkdown(src));

/** `noteText` on one line: an option of a list drops line breaks, which would glue the words. */
export const noteLine = (src: string): string => onOneLine(noteText(src));

/** The text of a note to search by: without the markup, but with the characters as typed. */
export const noteQuery = (src: string): string => onOneLine(htmlText(parseMarkdownAsTyped(src)));
