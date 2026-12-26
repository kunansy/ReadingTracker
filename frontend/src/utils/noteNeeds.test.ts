// @vitest-environment jsdom
import { expect, it } from "vitest";

import { findNeeds } from "./noteNeeds";
import { parseMarkdown } from "./parseMarkdown";

const needsOf = (src: string) => findNeeds(parseMarkdown(src));

it.each(["$x$", "a $$x$$ b", "$$\nx\n$$", "- $x$"])("a formula is needed by %j", (src) => {
  expect(needsOf(src)).toEqual({ formula: true, highlight: false });
});

it.each(["python", "rust", "cpp", "c++", "C++", "latex", "**python**", "**python", "**c**++"])(
  "a highlighter is needed by %s",
  (name) => {
    expect(needsOf(`\`\`\`${name}\nx\n\`\`\``)).toEqual({ formula: false, highlight: true });
  },
);

it.each([
  "it costs $5 and $10",
  "`$x$`",
  "`code`",
  "```\n$x$\n```",
  "```go\nx\n```",
  "```python3\nx\n```",
  '<span class="formula">x</span> <code class="language-python">',
  "[a](https://e.com '<span class=\"formula\">')",
])("nothing is needed by %j", (src) => {
  expect(needsOf(src)).toEqual({ formula: false, highlight: false });
});
