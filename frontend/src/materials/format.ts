import type { MaterialTypesEnum } from "../api/schema";

export function itemsLabel(materialType: MaterialTypesEnum): string {
  if (materialType === "lecture") {
    return "Minutes";
  }
  if (materialType === "course") {
    return "Lectures";
  }
  return "Pages";
}

export function itemsLabelLower(materialType: MaterialTypesEnum): string {
  return itemsLabel(materialType).toLowerCase();
}

type RereadVerb = { action: string; done: string };

const REREAD_VERBS: Record<MaterialTypesEnum, RereadVerb> = {
  book: { action: "Re-read", done: "Re-read" },
  article: { action: "Re-read", done: "Re-read" },
  lecture: { action: "Re-watch", done: "Re-watched" },
  course: { action: "Re-watch", done: "Re-watched" },
  audiobook: { action: "Re-listen", done: "Re-listened" },
};

/** What going through a completed material once more is called: "Re-read", "Re-watch". */
export function rereadActionLabel(materialType: MaterialTypesEnum): string {
  return REREAD_VERBS[materialType].action;
}

/** The same in the past: "Re-read", "Re-watched". */
export function rereadDoneLabel(materialType: MaterialTypesEnum): string {
  return REREAD_VERBS[materialType].done;
}

export function timesLabel(count: number): string {
  if (count === 1) {
    return "1 time";
  }
  return `${count} times`;
}
