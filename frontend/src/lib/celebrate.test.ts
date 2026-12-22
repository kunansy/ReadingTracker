// @vitest-environment jsdom
import { afterEach, describe, expect, test, vi } from "vitest";

import type { MotionPreference } from "../motion/motionPreference";
import { type BurstEnvironment, burstFrom, PARTICLE_CLASS, particleCount } from "./celebrate";

type FakeAnimation = { onfinish: (() => void) | null; oncancel: (() => void) | null };

const MIN_DURATION_MS = 1500;
const MAX_DURATION_MS = 2000;

function createFakeEnvironment(motion: MotionPreference, isMotionReduced = false) {
  const animations: FakeAnimation[] = [];
  const animate = vi.fn((_keyframes: Keyframe[], _options: KeyframeAnimationOptions) => {
    const animation: FakeAnimation = { onfinish: null, oncancel: null };
    animations.push(animation);
    return animation;
  });
  Object.defineProperty(window.HTMLElement.prototype, "animate", {
    configurable: true,
    value: animate,
  });
  // A fixed sequence instead of Math.random keeps durations and positions predictable.
  const sequence = [0.1, 0.9, 0.5];
  let calls = 0;
  const env: BurstEnvironment = {
    random: () => sequence[calls++ % sequence.length] ?? 0,
    document,
    prefersReducedMotion: () => isMotionReduced,
    getMotion: () => motion,
  };
  return { env, animate, animations };
}

function particles(): HTMLElement[] {
  return [...document.querySelectorAll<HTMLElement>(`.${PARTICLE_CLASS}`)];
}

afterEach(() => {
  document.body.replaceChildren();
  Reflect.deleteProperty(window.HTMLElement.prototype, "animate");
});

describe("particleCount", () => {
  test.each([
    ["calm", "small", 0],
    ["calm", "large", 40],
    ["playful", "small", 60],
    ["playful", "large", 150],
  ] as const)("%s motion with a %s burst gives %d particles", (motion, intensity, expected) => {
    expect(particleCount(motion, intensity)).toBe(expected);
  });
});

describe("burstFrom", () => {
  test("launches as many particles as the motion preference allows", () => {
    const { env } = createFakeEnvironment("playful");

    burstFrom({ x: 10, y: 20 }, "small", env);

    expect(particles()).toHaveLength(60);
  });

  test("draws nothing for a small burst in calm motion", () => {
    const { env, animate } = createFakeEnvironment("calm");

    burstFrom({ x: 10, y: 20 }, "small", env);

    expect(particles()).toHaveLength(0);
    expect(animate).not.toHaveBeenCalled();
  });

  test("draws nothing under reduced motion", () => {
    const { env } = createFakeEnvironment("playful", true);

    burstFrom({ x: 10, y: 20 }, "large", env);

    expect(particles()).toHaveLength(0);
  });

  test("starts every particle at the given point", () => {
    const { env, animate } = createFakeEnvironment("calm");

    burstFrom({ x: 10, y: 20 }, "large", env);

    const [keyframes] = animate.mock.calls[0]!;
    expect(keyframes[0]?.transform).toContain("translate(10px, 20px)");
  });

  test("starts from the centre of a rectangle", () => {
    const { env, animate } = createFakeEnvironment("calm");

    burstFrom(new DOMRect(100, 200, 40, 20), "large", env);

    const [keyframes] = animate.mock.calls[0]!;
    expect(keyframes[0]?.transform).toContain("translate(120px, 210px)");
  });

  test("animates only transform and opacity for at most two seconds", () => {
    const { env, animate } = createFakeEnvironment("calm");

    burstFrom({ x: 0, y: 0 }, "large", env);

    animate.mock.calls.forEach(([keyframes, options]) => {
      keyframes.forEach((keyframe) => {
        expect(Object.keys(keyframe).sort()).toEqual(["opacity", "transform"]);
      });
      expect(options.duration).toBeGreaterThanOrEqual(MIN_DURATION_MS);
      expect(options.duration).toBeLessThanOrEqual(MAX_DURATION_MS);
    });
  });

  test("removes a particle when its animation finishes or is cancelled", () => {
    const { env, animations } = createFakeEnvironment("calm");
    burstFrom({ x: 0, y: 0 }, "large", env);
    const [first, second, ...rest] = animations;

    first?.onfinish?.();
    second?.oncancel?.();

    expect(particles()).toHaveLength(38);

    rest.forEach((animation) => animation.onfinish?.());

    expect(particles()).toHaveLength(0);
  });

  test("leaves the page clean where the Web Animations API is missing", () => {
    const { env } = createFakeEnvironment("playful");
    Reflect.deleteProperty(window.HTMLElement.prototype, "animate");

    burstFrom({ x: 0, y: 0 }, "large", env);

    expect(particles()).toHaveLength(0);
  });
});
