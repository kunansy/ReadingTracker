/** The text of an HTML fragment. The fragment is parsed into an inert document, so nothing in it loads or runs. */
export function stripHtml(html: string): string {
  const parsed = new DOMParser().parseFromString(html, "text/html");
  return (parsed.body.textContent ?? "").trim();
}
