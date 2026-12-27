import type { HTMLAttributes, KeyboardEvent, PointerEvent, ReactNode, RefObject } from "react";

import { ChartTooltip } from "./ChartTooltip";
import { leaveUnlessTouch, useActiveIndex, type ArrowSteps } from "./useActiveIndex";
import { useElementWidth } from "./useElementWidth";

/** The measured width of a chart and the mark the pointer or the keyboard is on. */
export interface Frame {
  ref: RefObject<HTMLDivElement | null>;
  width: number;
  count: number;
  active: number | null;
  setActive: (index: number | null) => void;
  cursor: number;
  onKeyDown: (event: KeyboardEvent) => void;
  onFocus: () => void;
  onBlur: () => void;
}

/** What the tooltip says about the active mark. */
export interface Readout {
  /** Horizontal anchor inside the chart, in pixels. */
  x: number;
  title: string;
  body: ReactNode;
}

interface ChartFrameProps {
  frame: Frame;
  height: number;
  ariaLabel: string;
  /** How a screen reader reads the mark at `index` out. */
  describe: (index: number) => string;
  /** Nothing while no mark is active. */
  readout?: Readout | undefined;
  /** For a chart whose marks have no area of their own: `x` is counted from the left edge. */
  onPointerAt?: (x: number) => void;
  /** The content of the picture; a mark carrying `data-index` becomes active under the pointer. */
  children: ReactNode;
}

export function useChartFrame(count: number, steps?: ArrowSteps): Frame {
  const [ref, width] = useElementWidth<HTMLDivElement>();
  return { ref, width, count, ...useActiveIndex(count, steps) };
}

/** A slider over the marks; none of it for a chart without marks, which is a plain picture. */
function sliderProps(frame: Frame, valueText: string): HTMLAttributes<HTMLElement> {
  if (frame.count === 0) {
    return {};
  }
  return {
    tabIndex: 0,
    "aria-orientation": "horizontal",
    "aria-valuemin": 0,
    "aria-valuemax": frame.count - 1,
    "aria-valuenow": frame.cursor,
    "aria-valuetext": valueText,
  };
}

/** The focusable box of a chart: its picture, its keyboard and pointer handling, its tooltip. */
export function ChartFrame({
  frame,
  height,
  ariaLabel,
  describe,
  readout,
  onPointerAt,
  children,
}: ChartFrameProps) {
  const { ref, width, count, setActive } = frame;

  // One handler on the picture instead of closures on each of its marks.
  const pick = (event: PointerEvent<SVGSVGElement>) => {
    const index = event.target instanceof Element ? event.target.getAttribute("data-index") : null;
    if (index !== null) {
      setActive(Number(index));
    }
  };

  return (
    <div
      ref={ref}
      className="chart"
      role={count === 0 ? "img" : "slider"}
      {...sliderProps(frame, describe(frame.cursor))}
      aria-label={ariaLabel}
      onKeyDown={frame.onKeyDown}
      onFocus={frame.onFocus}
      onBlur={frame.onBlur}
      onPointerLeave={(event) => leaveUnlessTouch(event, setActive)}
      onPointerCancel={() => setActive(null)}
      onPointerMove={
        onPointerAt
          ? (event) => onPointerAt(event.clientX - event.currentTarget.getBoundingClientRect().left)
          : undefined
      }
    >
      <svg
        width={width}
        height={height}
        viewBox={`0 0 ${width} ${height}`}
        aria-hidden="true"
        onPointerOver={pick}
        onPointerDown={pick}
      >
        {children}
      </svg>

      {readout ? (
        <ChartTooltip x={readout.x} chartWidth={width} title={readout.title}>
          {readout.body}
        </ChartTooltip>
      ) : null}
    </div>
  );
}
