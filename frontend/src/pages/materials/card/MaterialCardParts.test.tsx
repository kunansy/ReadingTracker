// @vitest-environment jsdom
import { cleanup, render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it } from "vitest";

import { MaterialCardFooter } from "./MaterialCardFooter";
import { MaterialCardHeader } from "./MaterialCardHeader";
import { MaterialFacts } from "./MaterialFacts";
import { MaterialTags } from "./MaterialTags";

afterEach(cleanup);

describe("MaterialCardHeader", () => {
  it("shows the title as a heading with the type, the position and the badge", () => {
    render(
      <MaterialCardHeader
        type="book"
        title="SICP"
        authors="Abelson, Sussman"
        position={{ index: 3, total: 120 }}
        badge="Outlined"
      />,
    );

    expect(screen.getByRole("heading", { level: 2, name: "SICP" })).toBeTruthy();
    expect(screen.getByText("book")).toBeTruthy();
    expect(screen.getByText("Abelson, Sussman")).toBeTruthy();
    expect(screen.getByText("3 / 120")).toBeTruthy();
    expect(screen.getByText("Outlined")).toBeTruthy();
  });

  it("leaves out what it is not given", () => {
    const { container } = render(<MaterialCardHeader type="book" title="SICP" />);

    expect(container.querySelector(".material-card__authors")).toBeNull();
    expect(container.querySelector(".material-card__position")).toBeNull();
    expect(container.querySelector(".material-card__badge")).toBeNull();
  });
});

describe("MaterialFacts", () => {
  it("pairs every label with its value", () => {
    render(
      <MaterialFacts
        title="Forecast"
        facts={[
          { label: "Pages", value: 657 },
          { label: "Duration", value: "11 days" },
        ]}
      />,
    );

    expect(screen.getByRole("heading", { level: 3, name: "Forecast" })).toBeTruthy();
    expect(screen.getByText("Pages").nextElementSibling?.textContent).toBe("657");
    expect(screen.getByText("Duration").nextElementSibling?.textContent).toBe("11 days");
  });
});

describe("MaterialTags", () => {
  it("lists every tag", () => {
    render(<MaterialTags tags={["classic", "novel"]} />);

    const items = screen.getAllByRole("listitem").map((item) => item.textContent);
    expect(items).toEqual(["classic", "novel"]);
  });

  it("renders nothing without tags", () => {
    const { container } = render(<MaterialTags tags={[]} />);

    expect(container.innerHTML).toBe("");
  });
});

describe("MaterialCardFooter", () => {
  it("puts the toggle before the action", () => {
    render(
      <MaterialCardFooter toggle={<button type="button">Analytics</button>}>
        <button type="button">Start</button>
      </MaterialCardFooter>,
    );

    const names = screen.getAllByRole("button").map((button) => button.textContent);
    expect(names).toEqual(["Analytics", "Start"]);
  });

  it("has no action slot without an action", () => {
    const { container } = render(<MaterialCardFooter />);

    expect(container.querySelector(".material-card__action")).toBeNull();
  });
});
