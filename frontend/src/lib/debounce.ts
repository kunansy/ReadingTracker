import { useEffect, useState } from "react";

/** `initial` is what is returned until the first value has settled: by default the value itself. */
export function useDebounce<T>(value: T, delay: number, initial: T = value): T {
  const [debounced, setDebounced] = useState(initial);

  useEffect(() => {
    const id = setTimeout(() => setDebounced(value), delay);
    return () => clearTimeout(id);
  }, [value, delay]);

  return debounced;
}
