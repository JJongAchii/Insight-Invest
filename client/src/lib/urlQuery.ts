// Updates the current URL's query string with history.pushState. A null value
// removes the key. Pushes only when the URL actually changes, so repeated
// clicks do not stack identical history entries. Next's useSearchParams
// follows pushState, which keeps the URL the single source of truth.
export function pushQuery(values: Record<string, string | null>): void {
  const url = new URL(window.location.href);
  Object.entries(values).forEach(([key, value]) => {
    if (value === null) url.searchParams.delete(key);
    else url.searchParams.set(key, value);
  });
  if (url.href !== window.location.href) window.history.pushState(null, "", url);
}
