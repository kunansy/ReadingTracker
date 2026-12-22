import { act, renderHook } from "@testing-library/react";

import { type MotionPreference, useMotionPreference } from "../motion/motionPreference";

/** Switches the motion tone the way the settings page does; pass "calm" in a cleanup to undo it. */
export function chooseMotion(motion: MotionPreference): void {
  const { result, unmount } = renderHook(() => useMotionPreference());
  act(() => {
    result.current[1](motion);
  });
  unmount();
}
