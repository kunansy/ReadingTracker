// The Swedish locale writes dates as ISO 8601: "2026-01-02 03:04:05".
const ISO_LIKE_LOCALE = "sv-SE";

function format(value: string, options: Intl.DateTimeFormatOptions): string {
  const date = new Date(value);
  if (Number.isNaN(date.getTime())) {
    return value;
  }
  return new Intl.DateTimeFormat(ISO_LIKE_LOCALE, options).format(date);
}

/** `timeZone` defaults to the one of the browser. */
export function formatDateTime(value: string, timeZone?: string): string {
  return format(value, { dateStyle: "short", timeStyle: "medium", timeZone });
}

/** `timeZone` defaults to the one of the browser. */
export function formatDate(value: string, timeZone?: string): string {
  return format(value, { dateStyle: "short", timeZone });
}
