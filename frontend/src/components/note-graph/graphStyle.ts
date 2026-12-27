import type { StylesheetJson } from "cytoscape";

import { NODE_SHAPES, SERIES_COLORS, type SeriesColor } from "./elements";

/** The colours and the font of the page, resolved: a canvas knows no custom properties. */
export interface GraphPalette {
  text: string;
  surface: string;
  edge: string;
  accent: string;
  series: Readonly<Record<SeriesColor, string>>;
  fontFamily: string;
}

export function readPalette(host: HTMLElement): GraphPalette {
  const probe = document.createElement("span");
  probe.hidden = true;
  host.append(probe);
  const { fontFamily } = getComputedStyle(host);
  const read = (token: string): string => {
    probe.style.color = `var(${token})`;
    return getComputedStyle(probe).color;
  };
  const palette: GraphPalette = {
    text: read("--color-text"),
    surface: read("--color-surface"),
    edge: read("--color-muted-text"),
    accent: read("--color-accent"),
    series: {
      1: read("--chart-series-1"),
      2: read("--chart-series-2"),
      3: read("--chart-series-3"),
      4: read("--chart-series-4"),
      5: read("--chart-series-5"),
    },
    fontFamily,
  };
  probe.remove();
  return palette;
}

export const DIMMED = "is-dimmed";
export const NEAR = "is-near";
export const ACTIVE = "is-active";

const MIN_LABEL_PX = 9;

/** `unit` is how many pixels of the screen 1/16 rem takes: the root font grows with the screen. */
export function buildStyle(palette: GraphPalette, unit: number): StylesheetJson {
  const series = SERIES_COLORS.map((color) => ({
    selector: `node[color = ${color}]`,
    style: { "background-color": palette.series[color], "border-color": palette.series[color] },
  }));
  const shapes = NODE_SHAPES.map((shape) => ({
    selector: `node[shape = "${shape}"]`,
    style: { shape },
  }));
  return [
    {
      selector: "node",
      style: {
        width: "data(size)",
        height: "data(size)",
        label: "data(label)",
        color: palette.text,
        "font-family": palette.fontFamily,
        "font-size": 12,
        "min-zoomed-font-size": MIN_LABEL_PX * unit,
        "text-wrap": "wrap",
        "text-max-width": "130px",
        "text-valign": "bottom",
        "text-margin-y": 4,
        "text-outline-color": palette.surface,
        "text-outline-width": 2,
        "text-background-color": palette.surface,
        "text-background-opacity": 0.7,
      },
    },
    ...series,
    ...shapes,
    {
      selector: "node[?isOtherMaterial]",
      style: { "background-color": palette.surface, "border-width": 4 },
    },
    {
      selector: "node[?isFocus]",
      style: {
        "font-weight": "bold",
        "outline-width": 4,
        "outline-offset": 4,
        "outline-color": palette.accent,
      },
    },
    {
      selector: "edge",
      style: {
        width: 1.5,
        "curve-style": "straight",
        "line-color": palette.edge,
        "target-arrow-color": palette.edge,
        "target-arrow-shape": "triangle",
      },
    },
    { selector: `.${DIMMED}`, style: { opacity: 0.15 } },
    {
      selector: `edge.${NEAR}`,
      style: { width: 3, "line-color": palette.text, "target-arrow-color": palette.text },
    },
    { selector: `node.${NEAR}`, style: { "z-index": 1 } },
    {
      selector: `node.${ACTIVE}`,
      style: { "z-index": 2, "border-width": 4, "border-color": palette.text },
    },
  ];
}
