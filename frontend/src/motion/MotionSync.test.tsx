// @vitest-environment jsdom
import { act, cleanup, render, renderHook } from "@testing-library/react";
import { afterEach, describe, expect, test } from "vitest";

import { chooseMotion } from "../test/motion";
import { getMotionPreference, useMotionPreference } from "./motionPreference";
import { MotionSync } from "./MotionSync";

describe("MotionSync", () => {
  afterEach(() => {
    chooseMotion("calm");
    cleanup();
    localStorage.clear();
  });

  test("marks the document as calm by default", () => {
    render(<MotionSync />);

    expect(document.documentElement.getAttribute("data-motion")).toBe("calm");
  });

  test("follows a change of the preference", () => {
    render(<MotionSync />);
    const { result } = renderHook(() => useMotionPreference());

    act(() => {
      result.current[1]("playful");
    });

    expect(document.documentElement.getAttribute("data-motion")).toBe("playful");
    expect(result.current[0]).toBe("playful");
    expect(getMotionPreference()).toBe("playful");
    expect(localStorage.getItem("motion")).toBe("playful");
  });
});
