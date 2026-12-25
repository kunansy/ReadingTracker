// @vitest-environment jsdom
import { act, cleanup, render, renderHook } from "@testing-library/react";
import type { RefObject } from "react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { useDateDialog } from "./useDateDialog";

const showModal = vi.fn();
const close = vi.fn();

function Dialog({ dialogRef }: { dialogRef: RefObject<HTMLDialogElement | null> }) {
  return <dialog ref={dialogRef} />;
}

function renderDialog() {
  const hook = renderHook(() => useDateDialog<string>());
  render(<Dialog dialogRef={hook.result.current.ref} />);
  return hook.result;
}

beforeEach(() => {
  showModal.mockClear();
  close.mockClear();
  HTMLDialogElement.prototype.showModal = showModal;
  HTMLDialogElement.prototype.close = close;
  vi.useFakeTimers({ toFake: ["Date"], now: new Date("2026-03-15T12:00:00") });
});

afterEach(() => {
  cleanup();
  vi.useRealTimers();
});

describe("useDateDialog", () => {
  it("has no target and no date until it is opened", () => {
    const dialog = renderDialog();

    expect(dialog.current.target).toBeNull();
    expect(dialog.current.date).toBe("");
    expect(showModal).not.toHaveBeenCalled();
  });

  it("opens the dialog for the target on today", () => {
    const dialog = renderDialog();

    act(() => {
      dialog.current.open("material");
    });

    expect(dialog.current.target).toBe("material");
    expect(dialog.current.date).toBe("2026-03-15");
    expect(showModal).toHaveBeenCalledTimes(1);
  });

  it("starts from today again after another date was chosen", () => {
    const dialog = renderDialog();
    act(() => {
      dialog.current.open("material");
    });
    act(() => {
      dialog.current.setDate("2026-03-10");
    });
    expect(dialog.current.date).toBe("2026-03-10");

    act(() => {
      dialog.current.open("other");
    });

    expect(dialog.current.target).toBe("other");
    expect(dialog.current.date).toBe("2026-03-15");
  });

  it("closes the dialog and forgets the target separately", () => {
    const dialog = renderDialog();
    act(() => {
      dialog.current.open("material");
    });

    act(() => {
      dialog.current.close();
    });
    expect(close).toHaveBeenCalledTimes(1);
    expect(dialog.current.target).toBe("material");

    act(() => {
      dialog.current.clearTarget();
    });
    expect(dialog.current.target).toBeNull();
  });
});
