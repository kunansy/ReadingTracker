import { useState, type Dispatch, type SetStateAction } from "react";

/**
 * A draft of what the URL holds: edited freely, and read again when the URL changes
 * (a submit, the back button).
 */
export function useUrlState<T>(
  searchParams: URLSearchParams,
  read: (params: URLSearchParams) => T,
): [T, Dispatch<SetStateAction<T>>] {
  const urlKey = searchParams.toString();
  const [syncedUrl, setSyncedUrl] = useState(urlKey);
  const [state, setState] = useState(() => read(searchParams));

  if (syncedUrl !== urlKey) {
    setSyncedUrl(urlKey);
    setState(read(searchParams));
  }

  return [state, setState];
}
