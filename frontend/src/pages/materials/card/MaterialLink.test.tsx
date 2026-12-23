// @vitest-environment jsdom
import { cleanup, render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it } from "vitest";

import { MaterialLink } from "./MaterialLink";

afterEach(cleanup);

describe("MaterialLink", () => {
  it.each(["http://example.com/book", "https://www.example.com/book?page=2"])(
    "links a web address %s by its host",
    (link) => {
      render(<MaterialLink link={link} />);

      const anchor = screen.getByRole("link", { name: "example.com" });
      expect(anchor.getAttribute("href")).toBe(link);
      expect(anchor.getAttribute("rel")).toBe("noopener noreferrer");
    },
  );

  it.each(["javascript:alert(1)", "data:text/html,<b>x</b>", "shelf 3, second row", ""])(
    "leaves %j as text",
    (link) => {
      const { container } = render(<MaterialLink link={link} />);

      expect(screen.queryByRole("link")).toBeNull();
      expect(container.textContent).toBe(link);
    },
  );
});
