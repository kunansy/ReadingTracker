// @vitest-environment jsdom
import { act, cleanup, render } from "@testing-library/react";
import { afterEach, describe, expect, test } from "vitest";

import { CountUp, type CountUpEnvironment } from "./CountUp";

const DURATION_MS = 100;

function createFakeEnvironment(isMotionReduced = false) {
  let time = 0;
  let nextHandle = 1;
  const frames = new Map<number, () => void>();
  const env: CountUpEnvironment = {
    now: () => time,
    requestFrame: (step) => {
      const handle = nextHandle++;
      frames.set(handle, step);
      return handle;
    },
    cancelFrame: (handle) => {
      frames.delete(handle);
    },
    prefersReducedMotion: () => isMotionReduced,
  };

  return {
    env,
    pendingFrames: () => frames.size,
    advance(ms: number) {
      time += ms;
      const due = [...frames.values()];
      frames.clear();
      act(() => {
        due.forEach((step) => step());
      });
    },
  };
}

function texts(container: HTMLElement) {
  return {
    spoken: container.querySelector(".visually-hidden")?.textContent,
    shown: container.querySelector('[aria-hidden="true"]')?.textContent,
  };
}

afterEach(cleanup);

describe("CountUp", () => {
  test("shows the value at once on the first render", () => {
    const fake = createFakeEnvironment();

    const { container } = render(<CountUp value={1200} env={fake.env} />);

    expect(texts(container)).toEqual({ spoken: "1,200", shown: "1,200" });
    expect(fake.pendingFrames()).toBe(0);
  });

  test("counts from the previous value to the new one", () => {
    const fake = createFakeEnvironment();
    const { container, rerender } = render(
      <CountUp value={0} env={fake.env} durationMs={DURATION_MS} />,
    );

    rerender(<CountUp value={100} env={fake.env} durationMs={DURATION_MS} />);

    expect(texts(container)).toEqual({ spoken: "100", shown: "0" });

    fake.advance(DURATION_MS / 2);

    const halfway = Number(texts(container).shown);
    expect(halfway).toBeGreaterThan(0);
    expect(halfway).toBeLessThan(100);
    expect(Number.isInteger(halfway)).toBe(true);

    fake.advance(DURATION_MS / 2);

    expect(texts(container)).toEqual({ spoken: "100", shown: "100" });
    expect(fake.pendingFrames()).toBe(0);
  });

  test("starts a new count from the number on screen when the value changes midway", () => {
    const fake = createFakeEnvironment();
    const { container, rerender } = render(
      <CountUp value={0} env={fake.env} durationMs={DURATION_MS} />,
    );
    rerender(<CountUp value={100} env={fake.env} durationMs={DURATION_MS} />);
    fake.advance(DURATION_MS / 2);
    const halfway = Number(texts(container).shown);

    rerender(<CountUp value={0} env={fake.env} durationMs={DURATION_MS} />);

    expect(Number(texts(container).shown)).toBe(halfway);
    expect(fake.pendingFrames()).toBe(1);

    fake.advance(DURATION_MS);

    expect(texts(container)).toEqual({ spoken: "0", shown: "0" });
  });

  test("jumps straight to the value under reduced motion", () => {
    const fake = createFakeEnvironment(true);
    const { container, rerender } = render(<CountUp value={5} env={fake.env} />);

    rerender(<CountUp value={50} env={fake.env} />);

    expect(texts(container)).toEqual({ spoken: "50", shown: "50" });
    expect(fake.pendingFrames()).toBe(0);
  });

  test("stops the count when it unmounts", () => {
    const fake = createFakeEnvironment();
    const { rerender, unmount } = render(<CountUp value={0} env={fake.env} />);
    rerender(<CountUp value={100} env={fake.env} />);

    unmount();

    expect(fake.pendingFrames()).toBe(0);
  });
});
