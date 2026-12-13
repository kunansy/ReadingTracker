interface KeyedQuery {
  queryKey: readonly unknown[];
}

function isSameExceptTheme(previous: readonly unknown[], current: readonly unknown[]): boolean {
  return JSON.stringify(previous.slice(0, -1)) === JSON.stringify(current.slice(0, -1));
}

/**
 * `placeholderData` for a query whose key ends with the theme: a theme switch redraws the
 * picture in place, while any other change of the key starts from the loading state.
 */
export function keepAcrossThemeSwitch<T>(queryKey: readonly unknown[]) {
  return (previous: T | undefined, previousQuery: KeyedQuery | undefined): T | undefined =>
    previousQuery !== undefined && isSameExceptTheme(previousQuery.queryKey, queryKey)
      ? previous
      : undefined;
}
