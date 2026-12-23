import { Fragment } from "react";

import type { TextRange } from "../lib/textMatch";

type HighlightProps = {
  text: string;
  /** In the order of the text and without overlaps. */
  ranges: readonly TextRange[];
};

export function Highlight({ text, ranges }: HighlightProps) {
  const tail = ranges.at(-1)?.end ?? 0;

  return (
    <>
      {ranges.map(({ start, end }, i) => (
        <Fragment key={start}>
          {text.slice(ranges[i - 1]?.end ?? 0, start)}
          <mark>{text.slice(start, end)}</mark>
        </Fragment>
      ))}
      {text.slice(tail)}
    </>
  );
}
