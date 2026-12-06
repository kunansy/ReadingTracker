// @vitest-environment jsdom
import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { useState } from "react";
import { afterEach, describe, expect, it } from "vitest";

import type { SanitizedInput } from "../tags";
import { ComboboxInput, ComboboxList, ComboboxRoot } from "./Combobox";

afterEach(() => {
  cleanup();
});

function TagsField({
  initial = [],
  maxSelected,
  sanitizeInput,
  toCreated,
}: {
  initial?: string[];
  maxSelected?: number;
  sanitizeInput?: (raw: string) => SanitizedInput;
  toCreated?: (input: string) => string;
}) {
  const [tags, setTags] = useState<string[]>(initial);
  return (
    <>
      <ComboboxRoot
        value={tags}
        onChange={setTags}
        options={[]}
        multiple
        allowCreate
        maxSelected={maxSelected}
        sanitizeInput={sanitizeInput}
        toCreated={toCreated}
      >
        <ComboboxInput placeholder="tags" />
        <ComboboxList />
      </ComboboxRoot>
      <output>{tags.join(",")}</output>
    </>
  );
}

function type(value: string) {
  const input = screen.getByPlaceholderText<HTMLInputElement>("tags");
  fireEvent.focus(input);
  fireEvent.change(input, { target: { value } });
  return input;
}

describe("Combobox", () => {
  const dropDashes = (raw: string): SanitizedInput => {
    const value = raw.replace(/-/g, "");
    return { value, notice: value === raw ? null : "dashes dropped" };
  };

  it("passes the typed text through sanitizeInput", () => {
    render(<TagsField sanitizeInput={dropDashes} />);

    expect(type("sci-fi").value).toBe("scifi");
  });

  it("shows the sanitizeInput notice and links it to the input", () => {
    render(<TagsField sanitizeInput={dropDashes} />);

    const input = type("sci-fi");

    const notice = screen.getByText("dashes dropped");
    expect(input.getAttribute("aria-describedby")).toBe(notice.id);
    expect(notice.getAttribute("aria-live")).toBe("polite");
  });

  it("clears the notice once the input is valid again", () => {
    render(<TagsField sanitizeInput={dropDashes} />);

    type("sci-fi");
    const input = type("scifix");

    expect(screen.queryByText("dashes dropped")).toBeNull();
    expect(input.hasAttribute("aria-describedby")).toBe(false);
  });

  it("clears the notice after a tag is created", () => {
    render(<TagsField sanitizeInput={dropDashes} />);

    fireEvent.keyDown(type("sci-fi"), { key: "Enter" });

    expect(screen.getByRole("status").textContent).toBe("scifi");
    expect(screen.queryByText("dashes dropped")).toBeNull();
  });

  it("creates the tag through toCreated", () => {
    render(<TagsField toCreated={(input) => input.replace(/_+$/, "")} />);

    const input = type("sci_");
    expect(screen.getByText('Create: "sci"')).toBeTruthy();
    fireEvent.keyDown(input, { key: "Enter" });

    expect(screen.getByRole("status").textContent).toBe("sci");
  });

  it("does not offer to create a tag that toCreated empties", () => {
    render(<TagsField toCreated={(input) => input.replace(/_+/g, "")} />);

    fireEvent.keyDown(type("__"), { key: "Enter" });

    expect(screen.getByRole("status").textContent).toBe("");
    expect(screen.queryByText(/^Create:/)).toBeNull();
  });

  it("keeps the typed text as is without sanitizeInput", () => {
    render(<TagsField />);

    expect(type("sci-fi").value).toBe("sci-fi");
  });

  it("creates a tag while under maxSelected", () => {
    render(<TagsField initial={["a"]} maxSelected={2} />);

    fireEvent.keyDown(type("b"), { key: "Enter" });

    expect(screen.getByRole("status").textContent).toBe("a,b");
  });

  it("does not create a tag once maxSelected is reached", () => {
    render(<TagsField initial={["a", "b"]} maxSelected={2} />);

    fireEvent.keyDown(type("c"), { key: "Enter" });

    expect(screen.getByRole("status").textContent).toBe("a,b");
    expect(screen.queryByText('Create: "c"')).toBeNull();
  });

  it("explains why nothing more can be selected once maxSelected is reached", () => {
    render(<TagsField initial={["a", "b"]} maxSelected={2} />);

    const input = type("c");
    const notice = screen.getByText("At most 2 items can be selected");

    expect(input.getAttribute("aria-describedby")).toBe(notice.id);
  });

  it("drops the maxSelected notice once an item is removed", () => {
    render(<TagsField initial={["a", "b"]} maxSelected={2} />);

    fireEvent.click(screen.getByText("b ×"));

    expect(screen.queryByText("At most 2 items can be selected")).toBeNull();
  });

  describe("single choice", () => {
    function MaterialField({
      allowCreate = false,
      clearOnErase = false,
    }: {
      allowCreate?: boolean;
      clearOnErase?: boolean;
    }) {
      const [value, setValue] = useState("");
      return (
        <>
          <ComboboxRoot
            value={value}
            onChange={setValue}
            options={["apple", "apricot", "banana"]}
            allowCreate={allowCreate}
            clearOnErase={clearOnErase}
          >
            <ComboboxInput placeholder="fruit" aria-label="Fruit" />
            <ComboboxList />
          </ComboboxRoot>
          <output>{value}</output>
        </>
      );
    }

    function typeFruit(value: string) {
      const input = screen.getByPlaceholderText<HTMLInputElement>("fruit");
      fireEvent.focus(input);
      fireEvent.change(input, { target: { value } });
      return input;
    }

    it("passes aria-label to the input", () => {
      render(<MaterialField />);

      expect(screen.getByLabelText("Fruit")).toBe(screen.getByPlaceholderText("fruit"));
    });

    it("selects the highlighted option on Enter", () => {
      render(<MaterialField />);
      const input = typeFruit("ap");

      fireEvent.keyDown(input, { key: "ArrowDown" });
      fireEvent.keyDown(input, { key: "Enter" });

      expect(screen.getByRole("status").textContent).toBe("apricot");
    });

    it("highlights the create item first and creates it on Enter", () => {
      render(<MaterialField allowCreate />);
      const input = typeFruit("ap");

      expect(screen.getByText('Create: "ap"').getAttribute("data-highlighted")).toBe("true");
      fireEvent.keyDown(input, { key: "Enter" });

      expect(screen.getByRole("status").textContent).toBe("ap");
    });

    it("selects the option below the create item after ArrowDown", () => {
      render(<MaterialField allowCreate />);
      const input = typeFruit("ap");

      fireEvent.keyDown(input, { key: "ArrowDown" });
      fireEvent.keyDown(input, { key: "Enter" });

      expect(screen.getByRole("status").textContent).toBe("apple");
    });

    it("selects nothing on Enter when no option matches", () => {
      render(<MaterialField />);
      const input = typeFruit("zzz");

      fireEvent.keyDown(input, { key: "ArrowDown" });
      fireEvent.keyDown(input, { key: "Enter" });

      expect(screen.getByRole("status").textContent).toBe("");
    });

    it("keeps the choice when the text is erased", () => {
      render(<MaterialField />);
      const input = typeFruit("ban");
      fireEvent.keyDown(input, { key: "Enter" });

      fireEvent.change(input, { target: { value: "" } });

      expect(screen.getByRole("status").textContent).toBe("banana");
    });

    it("clears the choice when the text is erased with clearOnErase", () => {
      render(<MaterialField clearOnErase />);
      const input = typeFruit("ban");
      fireEvent.keyDown(input, { key: "Enter" });
      expect(screen.getByRole("status").textContent).toBe("banana");

      fireEvent.change(input, { target: { value: "" } });

      expect(screen.getByRole("status").textContent).toBe("");
    });

    it("exposes the combobox pattern to assistive technology", () => {
      render(<MaterialField />);
      const input = screen.getByRole("combobox");
      expect(input.getAttribute("aria-expanded")).toBe("false");

      typeFruit("ap");

      const list = screen.getByRole("listbox");
      expect(input.getAttribute("aria-expanded")).toBe("true");
      expect(input.getAttribute("aria-controls")).toBe(list.id);
      expect(screen.getAllByRole("option").map((o) => o.textContent)).toEqual(["apple", "apricot"]);
    });

    it("points aria-activedescendant at the highlighted option", () => {
      render(<MaterialField />);
      const input = typeFruit("ap");

      fireEvent.keyDown(input, { key: "ArrowDown" });

      const apricot = screen.getByRole("option", { name: "apricot" });
      expect(input.getAttribute("aria-activedescendant")).toBe(apricot.id);
      expect(apricot.getAttribute("aria-selected")).toBe("true");
      expect(screen.getByRole("option", { name: "apple" }).getAttribute("aria-selected")).toBe(
        "false",
      );
    });

    it("closes the list when the focus leaves the input", () => {
      render(<MaterialField />);
      const input = typeFruit("ap");

      fireEvent.blur(input);

      expect(screen.queryByRole("listbox")).toBeNull();
      expect(input.getAttribute("aria-expanded")).toBe("false");
    });

    it("keeps the focus in the input while the list is pressed, so that it can be scrolled", () => {
      render(<MaterialField />);
      typeFruit("ap");

      const isDefaultKept = fireEvent.mouseDown(screen.getByRole("listbox"));

      expect(isDefaultKept).toBe(false);
    });

    it("selects an option on click", () => {
      render(<MaterialField />);
      typeFruit("ap");

      fireEvent.click(screen.getByRole("option", { name: "apricot" }));

      expect(screen.getByRole("status").textContent).toBe("apricot");
    });

    it("closes the list on Escape", () => {
      render(<MaterialField />);
      const input = typeFruit("ap");

      fireEvent.keyDown(input, { key: "Escape" });

      expect(screen.queryByText("apple")).toBeNull();
    });
  });
});
