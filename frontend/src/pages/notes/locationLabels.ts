import type { MaterialTypesEnum } from "../../api/schema";

interface LocationLabels {
  pageName: string;
  chapterName: string;
}

/** What the chapter and the page of a note are called in a material of the type. */
export function locationLabels(materialType: MaterialTypesEnum | undefined): LocationLabels {
  if (materialType === "lecture" || materialType === "audiobook") {
    return { pageName: "Minute", chapterName: "Chapter" };
  }
  if (materialType === "course") {
    return { pageName: "Lecture", chapterName: "Block" };
  }
  return { pageName: "Page", chapterName: "Chapter" };
}
