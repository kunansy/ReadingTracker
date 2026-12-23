import type { MaterialFact } from "./MaterialFacts";

const WEB_PROTOCOLS = ["http:", "https:"];

function parseWebUrl(link: string): URL | null {
  if (!URL.canParse(link)) {
    return null;
  }
  const url = new URL(link);
  if (!WEB_PROTOCOLS.includes(url.protocol)) {
    return null;
  }
  return url;
}

interface MaterialLinkProps {
  link: string;
}

/** Only a web address becomes a link: the value is typed by hand and may hold any scheme. */
export function MaterialLink({ link }: MaterialLinkProps) {
  const url = parseWebUrl(link);
  if (!url) {
    return <>{link}</>;
  }
  return (
    <a className="material-card__link" href={url.href} target="_blank" rel="noopener noreferrer">
      {url.hostname.replace(/^www\./, "")}
    </a>
  );
}

/** The link as a fact of a card, or nothing for a material without one. */
export function linkFacts(link: string | null | undefined): MaterialFact[] {
  if (!link) {
    return [];
  }
  return [{ label: "Link", value: <MaterialLink link={link} /> }];
}
