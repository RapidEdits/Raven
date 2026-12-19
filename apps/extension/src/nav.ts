/**
 * Navigation helpers shared by the background worker (pure functions, unit-tested).
 *
 * A URL that differs from the current one only by its #fragment is a same-document navigation: the browser
 * scrolls and fires no page-load events, so waiting for a load would always time out.
 */

export function isSameDocumentNavigation(current: string | undefined, target: string): boolean {
  if (!current) return false;
  try {
    const a = new URL(current);
    const b = new URL(target);
    if (!b.hash) return false; // same URL without a fragment reloads the page: a real navigation
    return a.origin === b.origin && a.pathname === b.pathname && a.search === b.search;
  } catch {
    return false;
  }
}
