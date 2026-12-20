import type { QueryClient } from "@tanstack/react-query";
import type { ComponentType } from "react";

import type { TrendKind } from "../../../api/schema";
import {
  activityCalendarOptions,
  knowledgeGrowthOptions,
  noteDensityOptions,
  outlineCandidatesOptions,
  outlineShareOptions,
  totalReadOptions,
  trendOptions,
} from "../../../system/queries";
import { ActivityCalendarSlide } from "./slides/ActivityCalendarSlide";
import { KnowledgeGrowthSlide } from "./slides/KnowledgeGrowthSlide";
import { NoteDensitySlide } from "./slides/NoteDensitySlide";
import { OutlineCandidatesSlide } from "./slides/OutlineCandidatesSlide";
import { OutlineShareSlide } from "./slides/OutlineShareSlide";
import { ReadingProgressSlide } from "./slides/ReadingProgressSlide";
import { TotalReadSlide } from "./slides/TotalReadSlide";
import { TrendSlide } from "./slides/TrendSlide";

export interface SlideProps {
  lastDays: number;
}

export interface Slide {
  id: string;
  title: string;
  /** Whether the period switch changes the slide. */
  usesPeriod: boolean;
  Content: ComponentType<SlideProps>;
  /**
   * Asks for the data of the slide before it is opened.
   * Left out where the request depends on data the page does not have yet.
   */
  prefetch?: (queryClient: QueryClient, lastDays: number) => Promise<unknown>;
}

export interface SlideGroup {
  id: string;
  title: string;
  slides: readonly Slide[];
}

function trendSlide(id: string, title: string, kind: TrendKind): Slide {
  return {
    id,
    title,
    usesPeriod: true,
    Content: (props) => <TrendSlide kind={kind} {...props} />,
    prefetch: (queryClient, lastDays) => queryClient.query(trendOptions(kind, lastDays)),
  };
}

const PAGES_SLIDE = trendSlide("pages", "Pages per day", "reading");

const READING: SlideGroup = {
  id: "reading",
  title: "Reading",
  slides: [
    PAGES_SLIDE,
    {
      id: "total-read",
      title: "Total read by type",
      usesPeriod: true,
      Content: TotalReadSlide,
      prefetch: (queryClient, lastDays) => queryClient.query(totalReadOptions(lastDays)),
    },
    {
      id: "reading-progress",
      title: "Reading progress",
      usesPeriod: true,
      Content: ReadingProgressSlide,
    },
    {
      id: "activity-calendar",
      title: "Activity calendar",
      usesPeriod: false,
      Content: ActivityCalendarSlide,
      prefetch: (queryClient) => queryClient.query(activityCalendarOptions()),
    },
  ],
};

export const GROUPS: readonly SlideGroup[] = [
  READING,
  {
    id: "notes",
    title: "Notes",
    slides: [
      trendSlide("notes", "Notes per day", "notes"),
      {
        id: "knowledge-growth",
        title: "Knowledge base growth",
        usesPeriod: true,
        Content: KnowledgeGrowthSlide,
        prefetch: (queryClient, lastDays) => queryClient.query(knowledgeGrowthOptions(lastDays)),
      },
      {
        id: "note-density",
        title: "Notes per 100 pages",
        usesPeriod: false,
        Content: NoteDensitySlide,
        prefetch: (queryClient) => queryClient.query(noteDensityOptions()),
      },
      {
        id: "almost-outlined",
        title: "Almost outlined",
        usesPeriod: false,
        Content: OutlineCandidatesSlide,
        prefetch: (queryClient) => queryClient.query(outlineCandidatesOptions()),
      },
    ],
  },
  {
    id: "materials",
    title: "Materials",
    slides: [
      trendSlide("completed", "Completed materials", "completed_materials"),
      trendSlide("repeated", "Repeated materials", "repeated_materials"),
      trendSlide("outlined", "Outlined materials", "outlined_materials"),
      {
        id: "outline-share",
        title: "Outline share",
        usesPeriod: false,
        Content: OutlineShareSlide,
        prefetch: (queryClient) => queryClient.query(outlineShareOptions()),
      },
    ],
  },
];

/** The slides one flip away from `slide`, the next one first; the carousel goes round. */
export function neighbours(group: SlideGroup, slide: Slide): Slide[] {
  const { slides } = group;
  const index = slides.indexOf(slide);
  const around = [slides[(index + 1) % slides.length], slides.at(index - 1)];
  return [...new Set(around)].filter(
    (candidate): candidate is Slide => candidate !== undefined && candidate !== slide,
  );
}

/** The group and the slide of a chart id; the first slide stands in for an unknown id. */
export function findSlide(chartId: string | null): { group: SlideGroup; slide: Slide } {
  for (const group of GROUPS) {
    const slide = group.slides.find((candidate) => candidate.id === chartId);
    if (slide) {
      return { group, slide };
    }
  }
  return { group: READING, slide: PAGES_SLIDE };
}
