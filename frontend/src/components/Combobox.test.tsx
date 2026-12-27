import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { useState } from "react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import type { SanitizedInput } from "../tags";
import { ComboboxInput, ComboboxList, ComboboxRoot } from "./Combobox";

const scrollIntoView = vi.fn();

beforeEach(() => {
  // jsdom has no layout, hence no scrollIntoView.
  Element.prototype.scrollIntoView = scrollIntoView;
});

afterEach(() => {
  cleanup();
  scrollIntoView.mockReset();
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

      expect(screen.queryByRole("listbox")).toBeNull();
    });

    it("opens the list again on a click into the focused input", () => {
      render(<MaterialField />);
      const input = typeFruit("ap");
      fireEvent.keyDown(input, { key: "Escape" });

      fireEvent.click(input);

      expect(screen.getByRole("listbox")).toBeTruthy();
    });

    it("scrolls to the option reached by the keyboard, not by the pointer", () => {
      render(<MaterialField />);
      const input = typeFruit("ap");

      fireEvent.mouseMove(screen.getByRole("option", { name: "apricot" }));
      expect(scrollIntoView).not.toHaveBeenCalled();

      fireEvent.keyDown(input, { key: "ArrowUp" });
      expect(scrollIntoView.mock.contexts).toEqual([screen.getByRole("option", { name: "apple" })]);
      expect(scrollIntoView).toHaveBeenCalledWith({ block: "nearest" });
    });
  });

  describe("text of the choice", () => {
    function LabelledField({ value, labels }: { value: string; labels: Record<string, string> }) {
      return (
        <ComboboxRoot
          value={value}
          onChange={() => {}}
          options={["1", "2"]}
          getOptionLabel={(id) => labels[id] ?? ""}
        >
          <ComboboxInput aria-label="Material" />
          <ComboboxList />
        </ComboboxRoot>
      );
    }

    const LABELS = { 1: "First", 2: "Second" };
    const shown = () => screen.getByLabelText<HTMLInputElement>("Material");

    it("shows a label that arrives after the value", () => {
      const { rerender } = render(<LabelledField value="1" labels={{}} />);
      expect(shown().value).toBe("");

      rerender(<LabelledField value="1" labels={LABELS} />);

      expect(shown().value).toBe("First");
    });

    it("replaces the typed text when the value is changed from outside", () => {
      const { rerender } = render(<LabelledField value="1" labels={LABELS} />);
      fireEvent.change(shown(), { target: { value: "sec" } });

      rerender(<LabelledField value="2" labels={LABELS} />);

      expect(shown().value).toBe("Second");
    });

    it("keeps what is being typed when the form around it renders again", () => {
      const { rerender } = render(<LabelledField value="1" labels={LABELS} />);
      fireEvent.change(shown(), { target: { value: "sec" } });

      rerender(<LabelledField value="1" labels={LABELS} />);

      expect(shown().value).toBe("sec");
    });

    it("goes back to the choice when the text is left without choosing", () => {
      render(<LabelledField value="1" labels={LABELS} />);
      fireEvent.change(shown(), { target: { value: "sec" } });

      fireEvent.blur(shown());

      expect(shown().value).toBe("First");
    });
  });

  describe("free text", () => {
    function AuthorField() {
      const [value, setValue] = useState("");
      return (
        <>
          <ComboboxRoot
            value={value}
            onChange={setValue}
            options={["Илья Мутовин", "İlhan Mutlu", "Эрик Кандель"]}
            freeText
          >
            <ComboboxInput type="search" aria-label="Author" maxLength={100} />
            <ComboboxList />
          </ComboboxRoot>
          <output>{value}</output>
        </>
      );
    }

    function typeAuthor(value: string) {
      const input = screen.getByLabelText<HTMLInputElement>("Author");
      fireEvent.focus(input);
      fireEvent.change(input, { target: { value } });
      return input;
    }

    const typed = () => screen.getByRole("status").textContent;

    it("reports every edit, the erasing included", () => {
      render(<AuthorField />);

      const input = typeAuthor("мут");
      expect(typed()).toBe("мут");
      expect(input.value).toBe("мут");

      typeAuthor("");
      expect(typed()).toBe("");
    });

    it("suggests an author in any case and marks the matching part", () => {
      render(<AuthorField />);

      typeAuthor("мутовин");

      const option = screen.getByRole("option");
      expect(option.textContent).toBe("Илья Мутовин");
      expect(option.querySelector("mark")?.textContent).toBe("Мутовин");
    });

    it("marks nothing when lowering the case shifts the letters", () => {
      render(<AuthorField />);

      typeAuthor("mutlu");

      const option = screen.getByRole("option");
      expect(option.textContent).toBe("İlhan Mutlu");
      expect(option.querySelector("mark")).toBeNull();
    });

    it("leaves Enter to the form until an option is highlighted", () => {
      render(<AuthorField />);
      const input = typeAuthor("мут");

      expect(input.hasAttribute("aria-activedescendant")).toBe(false);
      const isDefaultKept = fireEvent.keyDown(input, { key: "Enter" });

      expect(isDefaultKept).toBe(true);
      expect(typed()).toBe("мут");
      expect(screen.queryByRole("listbox")).toBeNull();
    });

    it("selects the option reached with ArrowDown", () => {
      render(<AuthorField />);
      const input = typeAuthor("мут");

      fireEvent.keyDown(input, { key: "ArrowDown" });
      const isDefaultKept = fireEvent.keyDown(input, { key: "Enter" });

      expect(isDefaultKept).toBe(false);
      expect(typed()).toBe("Илья Мутовин");
      expect(input.value).toBe("Илья Мутовин");
    });

    it("drops the highlight with ArrowUp from the first option", () => {
      render(<AuthorField />);
      const input = typeAuthor("мут");

      fireEvent.keyDown(input, { key: "ArrowDown" });
      fireEvent.keyDown(input, { key: "ArrowUp" });
      fireEvent.keyDown(input, { key: "Enter" });

      expect(typed()).toBe("мут");
    });

    it("does not highlight an option that opens under a resting pointer", () => {
      render(<AuthorField />);
      const input = typeAuthor("мут");

      fireEvent.mouseEnter(screen.getByRole("option"));
      fireEvent.keyDown(input, { key: "Enter" });

      expect(typed()).toBe("мут");
    });

    it("highlights the option the pointer moves over and selects it on Enter", () => {
      render(<AuthorField />);
      const input = typeAuthor("мут");
      const option = screen.getByRole("option");

      fireEvent.mouseMove(option);
      expect(option.getAttribute("data-highlighted")).toBe("true");
      fireEvent.keyDown(input, { key: "Enter" });

      expect(typed()).toBe("Илья Мутовин");
    });

    it("closes the list on Escape and keeps the text", () => {
      render(<AuthorField />);
      const input = typeAuthor("мут");

      const isDefaultKept = fireEvent.keyDown(input, { key: "Escape" });

      expect(isDefaultKept).toBe(false);
      expect(screen.queryByRole("listbox")).toBeNull();
      expect(typed()).toBe("мут");
    });

    it("forgets the highlight once the choice is made", () => {
      render(<AuthorField />);
      const input = typeAuthor("мут");
      fireEvent.click(screen.getByRole("option"));

      fireEvent.click(input);

      expect(input.hasAttribute("aria-activedescendant")).toBe(false);
    });

    it("passes the type and the length limit to the input", () => {
      render(<AuthorField />);

      const input = screen.getByLabelText<HTMLInputElement>("Author");

      expect(input.type).toBe("search");
      expect(input.maxLength).toBe(100);
    });
  });
});
