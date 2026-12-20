import type { ReactNode } from "react";

const EDGE_PX = 96;

interface ChartTooltipProps {
  /** Horizontal anchor inside the chart, in pixels. */
  x: number;
  chartWidth: number;
  title: string;
  children: ReactNode;
}

function alignment(x: number, chartWidth: number): "start" | "center" | "end" {
  if (x < EDGE_PX) return "start";
  if (x > chartWidth - EDGE_PX) return "end";
  return "center";
}

/** The readout of the mark under the pointer or the keyboard cursor. */
export function ChartTooltip({ x, chartWidth, title, children }: ChartTooltipProps) {
  return (
    <div
      className={`chart-tooltip chart-tooltip--${alignment(x, chartWidth)}`}
      style={{ left: x }}
      aria-hidden="true"
    >
      <p className="chart-tooltip__title">{title}</p>
      {children}
    </div>
  );
}
