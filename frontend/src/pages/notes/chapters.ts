const ALL_CHAPTERS_LABEL = "All chapters";
const NUMBER_PATTERN = /^\d+(\.\d+)*\.?$/;
const OPTION_PREFIX = "chapter:";

/** `null` is every chapter, an empty string the notes without a chapter. */
export type ChapterChoice = string | null;

export function chapterLabel(chapter: ChapterChoice, chapterName: string): string {
  if (chapter === null) {
    return ALL_CHAPTERS_LABEL;
  }
  if (chapter === "") {
    return `No ${chapterName.toLowerCase()}`;
  }
  return NUMBER_PATTERN.test(chapter) ? `${chapterName} ${chapter}` : chapter;
}

/** A form has only strings: the prefix tells an empty chapter from every chapter. */
export function toOptionValue(chapter: ChapterChoice): string {
  return chapter === null ? "" : `${OPTION_PREFIX}${chapter}`;
}

export function fromOptionValue(value: string): ChapterChoice {
  return value.startsWith(OPTION_PREFIX) ? value.slice(OPTION_PREFIX.length) : null;
}
