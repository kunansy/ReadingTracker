/** The values shown under a label, one per card that has it. */
export function factValues(label: string, root: ParentNode = document): string[] {
  return Array.from(root.querySelectorAll("dt"))
    .filter((term) => term.textContent === label)
    .map((term) => term.nextElementSibling?.textContent ?? "");
}
