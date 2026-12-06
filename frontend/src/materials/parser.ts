export type MaterialParser = "habr" | "youtube";

const PARSER_HOSTS: Readonly<Record<MaterialParser, readonly string[]>> = {
  habr: ["habr.com"],
  youtube: ["youtube.com", "youtu.be"],
};
const PARSERS: readonly MaterialParser[] = ["habr", "youtube"];

function isHostOf(host: string, domain: string): boolean {
  return host === domain || host.endsWith(`.${domain}`);
}

/** The parser that understands the page at `url`, or null when no parser does. */
export function materialParser(url: string): MaterialParser | null {
  if (!URL.canParse(url)) {
    return null;
  }
  const { protocol, hostname } = new URL(url);
  if (protocol !== "https:" && protocol !== "http:") {
    return null;
  }
  return (
    PARSERS.find((parser) => PARSER_HOSTS[parser].some((domain) => isHostOf(hostname, domain))) ??
    null
  );
}
