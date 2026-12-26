import { parseMarkdown, parseMarkdownAsTyped } from "./parseMarkdown";
import { stripHtml } from "./stripHtml";

const onOneLine = (text: string): string => text.replace(/\s+/g, " ");

/** The text of a note as the reader sees it, without the markup; a formula keeps its source. */
export const noteText = (src: string): string => stripHtml(parseMarkdown(src));

/**
 * The text of a note to search by: without the markup, but with the characters as typed. It is
 * on one line: an option of a list drops line breaks, which would glue the words.
 */
export const noteQuery = (src: string): string => onOneLine(stripHtml(parseMarkdownAsTyped(src)));
