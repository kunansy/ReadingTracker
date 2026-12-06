/** The text of a form field; a missing field or a file reads as an empty string. */
export function formText(data: FormData, name: string): string {
  const value = data.get(name);
  return typeof value === "string" ? value : "";
}
