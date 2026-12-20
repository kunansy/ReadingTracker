import type { ComponentType } from "react";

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
}

export interface SlideGroup {
  id: string;
  title: string;
  slides: readonly Slide[];
}

const PAGES_SLIDE: Slide = {
  id: "pages",
  title: "Pages per day",
  usesPeriod: true,
  Content: (props) => <TrendSlide kind="reading" {...props} />,
};

const READING: SlideGroup = {
  id: "reading",
  title: "Reading",
  slides: [
    PAGES_SLIDE,
    { id: "total-read", title: "Total read by type", usesPeriod: true, Content: TotalReadSlide },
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
    },
  ],
};

export const GROUPS: readonly SlideGroup[] = [
  READING,
  {
    id: "notes",
    title: "Notes",
    slides: [
      {
        id: "notes",
        title: "Notes per day",
        usesPeriod: true,
        Content: (props) => <TrendSlide kind="notes" {...props} />,
      },
      {
        id: "knowledge-growth",
        title: "Knowledge base growth",
        usesPeriod: true,
        Content: KnowledgeGrowthSlide,
      },
      {
        id: "note-density",
        title: "Notes per 100 pages",
        usesPeriod: false,
        Content: NoteDensitySlide,
      },
      {
        id: "almost-outlined",
        title: "Almost outlined",
        usesPeriod: false,
        Content: OutlineCandidatesSlide,
      },
    ],
  },
  {
    id: "materials",
    title: "Materials",
    slides: [
      {
        id: "completed",
        title: "Completed materials",
        usesPeriod: true,
        Content: (props) => <TrendSlide kind="completed_materials" {...props} />,
      },
      {
        id: "repeated",
        title: "Repeated materials",
        usesPeriod: true,
        Content: (props) => <TrendSlide kind="repeated_materials" {...props} />,
      },
      {
        id: "outlined",
        title: "Outlined materials",
        usesPeriod: true,
        Content: (props) => <TrendSlide kind="outlined_materials" {...props} />,
      },
      {
        id: "outline-share",
        title: "Outline share",
        usesPeriod: false,
        Content: OutlineShareSlide,
      },
    ],
  },
];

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
