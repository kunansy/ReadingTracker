import { describe, expect, it } from "vitest";

import { noteIdOf } from "./noteId";

const NOTE_ID = "11111111-1111-1111-1111-111111111111";
const OTHER_ID = "22222222-2222-2222-2222-222222222222";

describe("noteIdOf", () => {
  it.each([
    ["the path", NOTE_ID, `note_id=${OTHER_ID}`, NOTE_ID],
    ["the query when the path has no id", undefined, `note_id=${OTHER_ID}`, OTHER_ID],
    ["the query when the id of the path is invalid", "42", `note_id=${OTHER_ID}`, OTHER_ID],
    ["nothing when neither is valid", "42", "note_id=43", undefined],
    ["nothing for an empty address", undefined, "", undefined],
  ])("takes %s", (_source, param, query, expected) => {
    expect(noteIdOf(param, new URLSearchParams(query))).toBe(expected);
  });
});
