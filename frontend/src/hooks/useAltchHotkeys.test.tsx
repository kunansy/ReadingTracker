// @vitest-environment jsdom
import { cleanup, render, screen, waitFor } from "@testing-library/react";
import { useRef, useState } from "react";
import { afterEach, describe, expect, it, vi } from "vitest";

import { useAltchHotkeys } from "./useAltchHotkeys";

const NOTE_ID = "11111111-1111-1111-1111-111111111111";

function Field({ onError }: { onError?: (message: string) => void }) {
  const ref = useRef<HTMLTextAreaElement>(null);
  const [value, setValue] = useState("text");
  useAltchHotkeys(ref, value, setValue, { onError });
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
      expect((screen.getByRole("textbox") as HTMLTextAreaElement).value).toContain(
        `[[${NOTE_ID}]]`,
      ),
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
