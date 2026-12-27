// @vitest-environment jsdom
import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { afterEach, describe, expect, it, vi } from "vitest";

import { ChaptersNav } from "./ChaptersNav";

const CHAPTERS = ["", "1", "1.2", "Введение"];

function renderNav(props: Partial<Parameters<typeof ChaptersNav>[0]> = {}, url = "/notes") {
  const onSelect = vi.fn();
  render(
    <MemoryRouter initialEntries={[url]}>
      <ChaptersNav
        chapters={CHAPTERS}
        selected={null}
        chapterName="Chapter"
        onSelect={onSelect}
        {...props}
      />
    </MemoryRouter>,
  );
  return onSelect;
}

const linkNames = () => screen.getAllByRole("link").map((link) => link.textContent);
const toggle = () => screen.getByRole("button");

afterEach(() => {
  cleanup();
  vi.restoreAllMocks();
});

describe("ChaptersNav", () => {
  it("names the numbers and leaves the titles as they are", () => {
    renderNav();

    expect(linkNames()).toEqual([
      "All chapters",
      "No chapter",
      "Chapter 1",
      "Chapter 1.2",
      "Введение",
    ]);
  });

  it("calls a chapter what the material calls it", () => {
    renderNav({ chapterName: "Block", selected: "1" });

    expect(linkNames().slice(0, 3)).toEqual(["All chapters", "No block", "Block 1"]);
    expect(toggle().textContent).toBe("Chapters Block 1");
  });

  it("changes only the chapter in the URL", () => {
    renderNav({ selected: "1" }, "/notes?material_id=42&query=foo&chapter=1");

    expect(screen.getAllByRole("link").map((link) => link.getAttribute("href"))).toEqual([
      "/notes?material_id=42&query=foo",
      "/notes?material_id=42&query=foo&chapter=",
      "/notes?material_id=42&query=foo&chapter=1",
      "/notes?material_id=42&query=foo&chapter=1.2",
      `/notes?material_id=42&query=foo&chapter=${encodeURIComponent("Введение")}`,
    ]);
  });

  it.each([
    [null, "All chapters"],
    ["", "No chapter"],
    ["1.2", "Chapter 1.2"],
  ])("marks the selected chapter %j alone", (selected, name) => {
    renderNav({ selected });

    const current = screen.getAllByRole("link").filter((link) => link.hasAttribute("aria-current"));

    expect(current.map((link) => link.textContent)).toEqual([name]);
  });

  it("closes the list and focuses the toggle after a choice", () => {
    const onSelect = renderNav();
    fireEvent.click(toggle());
    expect(toggle().getAttribute("aria-expanded")).toBe("true");

    fireEvent.click(screen.getByRole("link", { name: "Chapter 1" }));

    expect(toggle().getAttribute("aria-expanded")).toBe("false");
    expect(document.activeElement).toBe(toggle());
    expect(onSelect).toHaveBeenCalledOnce();
  });

  it.each(["metaKey", "ctrlKey", "shiftKey", "altKey"])(
    "stays open when a click with %s opens the chapter elsewhere",
    (modifier) => {
      const onSelect = renderNav();
      fireEvent.click(toggle());

      fireEvent.click(screen.getByRole("link", { name: "Chapter 1" }), { [modifier]: true });

      expect(toggle().getAttribute("aria-expanded")).toBe("true");
      expect(onSelect).not.toHaveBeenCalled();
    },
  );

  it("closes on Escape", () => {
    renderNav();
    fireEvent.click(toggle());

    fireEvent.keyDown(screen.getByRole("link", { name: "Chapter 1" }), { key: "Escape" });

    expect(toggle().getAttribute("aria-expanded")).toBe("false");
    expect(document.activeElement).toBe(toggle());
  });

  it("leaves Escape alone while the list is closed", () => {
    renderNav();

    fireEvent.keyDown(screen.getByRole("link", { name: "Chapter 1" }), { key: "Escape" });

    expect(document.activeElement).toBe(document.body);
  });

  it("scrolls the list to a selected chapter that is out of its sight", () => {
    vi.spyOn(HTMLElement.prototype, "offsetTop", "get").mockReturnValue(900);
    vi.spyOn(HTMLElement.prototype, "offsetHeight", "get").mockReturnValue(40);
    vi.spyOn(Element.prototype, "clientHeight", "get").mockReturnValue(200);

    renderNav({ selected: "1.2" });

    expect(screen.getByRole("list").scrollTop).toBe(820);
  });
});
