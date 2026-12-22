// @vitest-environment jsdom
import { act, cleanup, fireEvent, renderHook, screen } from "@testing-library/react";
import { afterEach, describe, expect, test } from "vitest";

import {
  MAX_TOASTS,
  TOAST_DURATION_MS,
  Toaster,
  type ToasterEnvironment,
  ToasterProvider,
  type ToastOptions,
  useToast,
} from "./Toaster";

function createFakeTimers() {
  let nextHandle = 1;
  const timers = new Map<number, { onElapsed: () => void; delayMs: number }>();
  const env: ToasterEnvironment = {
    setTimer: (onElapsed, delayMs) => {
      const handle = nextHandle++;
      timers.set(handle, { onElapsed, delayMs });
      return handle;
    },
    clearTimer: (handle) => {
      timers.delete(handle);
    },
  };
  return {
    env,
    delays: () => [...timers.values()].map((timer) => timer.delayMs),
    elapse(delayMs: number) {
      const due = [...timers.entries()].filter(([, timer]) => timer.delayMs <= delayMs);
      act(() => {
        due.forEach(([handle, timer]) => {
          timers.delete(handle);
          timer.onElapsed();
        });
      });
    },
  };
}

let show: (options: ToastOptions) => void;
let hold: (isHeld: boolean) => void;

function renderToaster(env: ToasterEnvironment) {
  const { result } = renderHook(() => useToast(), {
    wrapper: ({ children }) => (
      <ToasterProvider env={env}>
        {children}
        <Toaster />
      </ToasterProvider>
    ),
  });
  show = result.current.showToast;
  hold = result.current.holdToasts;
}

function showToast(options: ToastOptions) {
  act(() => {
    show(options);
  });
}

function messages(): (string | null)[] {
  return [...document.querySelectorAll(".toast__message")].map((element) => element.textContent);
}

afterEach(cleanup);

describe("Toaster", () => {
  test("is a polite live region that starts empty", () => {
    renderToaster(createFakeTimers().env);

    const region = screen.getByRole("status");
    expect(region.getAttribute("aria-live")).toBe("polite");
    expect(region.classList.contains("toaster")).toBe(true);
    expect(region.childElementCount).toBe(0);
  });

  test("shows a toast with its detail in the success tone by default", () => {
    renderToaster(createFakeTimers().env);

    showToast({ message: "Log saved", detail: "35 pages today" });

    const toast = screen.getByText("Log saved").closest(".toast");
    expect(toast?.classList.contains("toast--success")).toBe(true);
    expect(toast?.classList.contains("motion-rise-in")).toBe(true);
    expect(screen.getByText("35 pages today")).toBeTruthy();
  });

  test("marks a milestone toast", () => {
    renderToaster(createFakeTimers().env);

    showToast({ message: "100 notes", tone: "milestone" });

    expect(
      screen.getByText("100 notes").closest(".toast")?.classList.contains("toast--milestone"),
    ).toBe(true);
  });

  test("dismisses a toast after the default duration", () => {
    const timers = createFakeTimers();
    renderToaster(timers.env);
    showToast({ message: "Log saved" });

    expect(timers.delays()).toEqual([TOAST_DURATION_MS]);
    expect(TOAST_DURATION_MS).toBe(5000);

    timers.elapse(TOAST_DURATION_MS);

    expect(messages()).toEqual([]);
    expect(timers.delays()).toEqual([]);
  });

  test.each([
    ["the pointer is over it", "pointerEnter", "pointerLeave"],
    ["it has the focus", "focus", "blur"],
  ] as const)("stays while %s and starts its time again after", (_, enter, leave) => {
    const timers = createFakeTimers();
    renderToaster(timers.env);
    showToast({ message: "Log saved" });
    const toast = document.querySelector(".toast");
    if (!toast) {
      throw new Error("the toast is expected to be shown");
    }

    fireEvent[enter](toast);

    expect(timers.delays()).toEqual([]);

    fireEvent[leave](toast);

    expect(timers.delays()).toEqual([TOAST_DURATION_MS]);
    expect(messages()).toEqual(["Log saved"]);
  });

  test("stays while the toasts are held and starts its time again after", () => {
    const timers = createFakeTimers();
    renderToaster(timers.env);
    showToast({ message: "Log saved" });

    act(() => hold(true));

    expect(timers.delays()).toEqual([]);

    act(() => hold(false));

    expect(timers.delays()).toEqual([TOAST_DURATION_MS]);
  });

  test("honours a custom duration", () => {
    const timers = createFakeTimers();
    renderToaster(timers.env);
    showToast({ message: "Quick", durationMs: 1000 });
    showToast({ message: "Slow" });

    timers.elapse(1000);

    expect(messages()).toEqual(["Slow"]);
  });

  test("closes on the close button", () => {
    const timers = createFakeTimers();
    renderToaster(timers.env);
    showToast({ message: "Log saved" });

    fireEvent.click(screen.getByRole("button", { name: "Dismiss notification" }));

    expect(messages()).toEqual([]);
    expect(timers.delays()).toEqual([]);
  });

  test("closes on Escape while the close button has focus", () => {
    renderToaster(createFakeTimers().env);
    showToast({ message: "Log saved" });
    const close = screen.getByRole("button", { name: "Dismiss notification" });
    close.focus();

    fireEvent.keyDown(close, { key: "Enter" });
    expect(messages()).toEqual(["Log saved"]);

    fireEvent.keyDown(close, { key: "Escape" });
    expect(messages()).toEqual([]);
  });

  test("keeps the three newest toasts", () => {
    renderToaster(createFakeTimers().env);

    ["one", "two", "three", "four"].forEach((message) => showToast({ message }));

    expect(MAX_TOASTS).toBe(3);
    expect(messages()).toEqual(["two", "three", "four"]);
  });

  test("showing a toast without a provider does nothing", () => {
    const { result } = renderHook(() => useToast());

    expect(() => result.current.showToast({ message: "nobody listens" })).not.toThrow();
  });
});
