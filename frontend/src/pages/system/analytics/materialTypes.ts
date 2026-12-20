import type { MaterialTypesEnum } from "../../../api/schema";

/** The colour slot of a material type: fixed, so a type keeps its colour on every chart. */
export const TYPE_SLOT: Readonly<Record<MaterialTypesEnum, number>> = {
  book: 1,
  lecture: 2,
  article: 3,
  audiobook: 4,
  course: 5,
};

export const TYPE_PLURAL: Readonly<Record<MaterialTypesEnum, string>> = {
  book: "Books",
  lecture: "Lectures",
  article: "Articles",
  audiobook: "Audiobooks",
  course: "Courses",
};

export const MATERIAL_TYPES = Object.keys(TYPE_SLOT) as MaterialTypesEnum[];
