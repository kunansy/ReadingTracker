import { useEffect, useId, useRef, useState, type KeyboardEvent, type MouseEvent } from "react";
import { Link, useSearchParams } from "react-router-dom";

import { chapterLabel } from "./chapters";

function chapterSearch(searchParams: URLSearchParams, chapter: string | null): string {
  const next = new URLSearchParams(searchParams);
  next.delete("chapter");
  if (chapter !== null) {
    next.set("chapter", chapter);
  }
  return next.toString();
}

/** A click with a modifier opens a tab or a window and leaves this page as it is. */
function opensElsewhere(event: MouseEvent): boolean {
  return event.metaKey || event.ctrlKey || event.shiftKey || event.altKey;
}

/** Scrolls the list alone: `scrollIntoView` would move the page too. */
function revealInList(list: HTMLElement, item: HTMLElement): void {
  const itemBottom = item.offsetTop + item.offsetHeight;
  const isVisible =
    item.offsetTop >= list.scrollTop && itemBottom <= list.scrollTop + list.clientHeight;
  if (!isVisible) {
    list.scrollTop = item.offsetTop - (list.clientHeight - item.offsetHeight) / 2;
  }
}

interface ChaptersNavProps {
  chapters: readonly string[];
  /** `null` is every chapter, an empty string the notes without a chapter. */
  selected: string | null;
  /** What the material calls its chapter. */
  chapterName: string;
  onSelect: () => void;
}

/** The chapters of one material: a side panel on a wide screen, a disclosure on a narrow one. */
export function ChaptersNav({ chapters, selected, chapterName, onSelect }: ChaptersNavProps) {
  const [searchParams] = useSearchParams();
  const [isOpen, setIsOpen] = useState(false);
  const toggleRef = useRef<HTMLButtonElement>(null);
  const listRef = useRef<HTMLUListElement>(null);
  const titleId = useId();
  const listId = useId();

  useEffect(() => {
    const list = listRef.current;
    const current = list?.querySelector<HTMLElement>("[aria-current]");
    if (list && current) {
      revealInList(list, current);
    }
  }, [selected, isOpen]);

  const close = () => {
    setIsOpen(false);
    // The focused link is about to be hidden. The panel has no toggle, so there focus stays.
    toggleRef.current?.focus();
  };
  const onKeyDown = (event: KeyboardEvent) => {
    if (event.key === "Escape" && isOpen) {
      close();
    }
  };

  return (
    <nav className="chapters-nav" aria-labelledby={titleId} data-open={isOpen}>
      <p className="chapters-nav__title" id={titleId}>
        Chapters
      </p>
      <button
        ref={toggleRef}
        type="button"
        className="chapters-nav__toggle"
        aria-expanded={isOpen}
        aria-controls={listId}
        onKeyDown={onKeyDown}
        onClick={() => {
          setIsOpen((wasOpen) => !wasOpen);
        }}
      >
        <span className="chapters-nav__toggle-title">Chapters</span>{" "}
        <span className="chapters-nav__toggle-value">{chapterLabel(selected, chapterName)}</span>
      </button>
      <ul className="chapters-nav__list" id={listId} ref={listRef}>
        {[null, ...chapters].map((chapter) => (
          <li key={chapter === null ? "all" : `chapter-${chapter}`}>
            <Link
              className="chapters-nav__link"
              to={{ search: chapterSearch(searchParams, chapter) }}
              aria-current={chapter === selected ? "true" : undefined}
              onKeyDown={onKeyDown}
              onClick={(event) => {
                if (opensElsewhere(event)) {
                  return;
                }
                close();
                onSelect();
              }}
            >
              {chapterLabel(chapter, chapterName)}
            </Link>
          </li>
        ))}
      </ul>
    </nav>
  );
}
