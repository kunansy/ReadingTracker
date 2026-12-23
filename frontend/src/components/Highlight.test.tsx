// @vitest-environment jsdom
import { cleanup, render } from "@testing-library/react";
import { afterEach, describe, expect, it } from "vitest";

import { Highlight } from "./Highlight";

afterEach(() => {
  cleanup();
});

describe("Highlight", () => {
  it("marks the ranges and keeps the whole text", () => {
    const { container } = render(
      <Highlight
        text="one two three"
        ranges={[
          { start: 0, end: 3 },
          { start: 8, end: 13 },
        ]}
      />,
    );

    expect(container.textContent).toBe("one two three");
    expect([...container.querySelectorAll("mark")].map((m) => m.textContent)).toEqual([
      "one",
      "three",
    ]);
  });

  it("renders the text alone without ranges", () => {
    const { container } = render(<Highlight text="<b>one</b>" ranges={[]} />);

    expect(container.innerHTML).toBe("&lt;b&gt;one&lt;/b&gt;");
  });
});
