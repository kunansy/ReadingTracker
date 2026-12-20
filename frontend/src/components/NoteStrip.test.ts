import { describe, expect, it } from "vitest";

import { noteLabel } from "./NoteStrip";

const MATERIAL_ID = "11111111-1111-1111-1111-111111111111";
const TITLES = { [MATERIAL_ID]: "The book" };

describe("noteLabel", () => {
  it("names a note by its title", () => {
    expect(noteLabel({ title: "Titled", materialId: MATERIAL_ID }, TITLES)).toBe("«Titled»");
  });

  it("names an untitled note by its material", () => {
    expect(noteLabel({ title: null, materialId: MATERIAL_ID }, TITLES)).toBe("«The book»");
  });

  it("names an untitled note of an unknown material as a note", () => {
    expect(noteLabel({ title: null, materialId: MATERIAL_ID }, {})).toBe("«Note»");
  });

  it("adds the chapter when there is one", () => {
    expect(noteLabel({ title: "Titled", materialId: MATERIAL_ID, chapter: "2" }, TITLES)).toBe(
      "«Titled», chapter 2",
    );
    expect(noteLabel({ title: "Titled", materialId: MATERIAL_ID, chapter: "" }, TITLES)).toBe(
      "«Titled»",
    );
  });
});
