// @vitest-environment jsdom
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { useRef, useState } from "react";
import { afterEach, describe, expect, it, vi } from "vitest";

import { useAltchHotkeys } from "./useAltchHotkeys";

const NOTE_ID = "11111111-1111-1111-1111-111111111111";

interface FieldProps {
  onError?: (message: string) => void;
  isMarkdown?: boolean;
}

function Field({ onError, isMarkdown }: FieldProps) {
  const ref = useRef<HTMLTextAreaElement>(null);
  const [value, setValue] = useState("text");
  useAltchHotkeys(ref, value, setValue, { onError, isMarkdown });
  return <textarea ref={ref} value={value} onChange={(e) => setValue(e.target.value)} />;
}

function stubClipboard(readText: () => Promise<string>) {
  vi.stubGlobal("navigator", { ...navigator, clipboard: { readText } });
}

function pressCtrlK(): KeyboardEvent {
  const event = new KeyboardEvent("keydown", {
    key: "k",
    ctrlKey: true,
    bubbles: true,
    cancelable: true,
  });
  screen.getByRole("textbox").dispatchEvent(event);
  return event;
}

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

describe("useAltchHotkeys Ctrl+K", () => {
  it("cancels the browser shortcut before reading the clipboard", () => {
    stubClipboard(() => Promise.resolve(NOTE_ID));
    render(<Field />);

    const event = pressCtrlK();

    expect(event.defaultPrevented).toBe(true);
  });

  it("inserts a link to the copied note id", async () => {
    stubClipboard(() => Promise.resolve(` ${NOTE_ID} `));
    render(<Field />);

    pressCtrlK();

    await waitFor(() =>
      expect(screen.getByRole<HTMLTextAreaElement>("textbox").value).toContain(`[[${NOTE_ID}]]`),
    );
  });

  it("reports a clipboard that cannot be read", async () => {
    stubClipboard(() => Promise.reject(new Error("denied")));
    const onError = vi.fn();
    render(<Field onError={onError} />);

    pressCtrlK();

    await waitFor(() => expect(onError).toHaveBeenCalledWith("Cannot read the clipboard: denied"));
  });
});

describe("useAltchHotkeys Alt+Arrow", () => {
  const field = () => screen.getByRole<HTMLTextAreaElement>("textbox");

  function press(init: KeyboardEventInit): boolean {
    field().setSelectionRange(2, 4);
    return !fireEvent.keyDown(field(), { altKey: true, ...init });
  }

  it.each([
    ["ArrowUp", "$te^{xt}$"],
    ["ArrowDown", "$te_{xt}$"],
  ])("makes an index with %s and keeps it selected", async (key, expected) => {
    render(<Field isMarkdown />);

    expect(press({ key })).toBe(true);

    expect(field().value).toBe(expected);
    await waitFor(() => expect([field().selectionStart, field().selectionEnd]).toEqual([5, 7]));
  });

  it.each(["ctrlKey", "metaKey", "shiftKey"])("leaves the arrow with %s to the browser", (key) => {
    render(<Field isMarkdown />);

    expect(press({ key: "ArrowUp", [key]: true })).toBe(false);
    expect(field().value).toBe("text");
  });

  it("leaves the arrow of a field without Markdown to the browser", () => {
    render(<Field />);

    expect(press({ key: "ArrowUp" })).toBe(false);
    expect(field().value).toBe("text");
  });

  it("changes nothing where no index can be", () => {
    render(<Field isMarkdown />);
    fireEvent.change(field(), { target: { value: "a`b`" } });

    expect(press({ key: "ArrowUp" })).toBe(true);
    expect(field().value).toBe("a`b`");
  });
});
