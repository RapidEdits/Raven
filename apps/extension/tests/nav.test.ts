/** T-NAV-01: same-document (#fragment) navigation is recognised, so Raven does not wait for a load that never comes. */
import { expect, test } from "vitest";
import { isSameDocumentNavigation } from "../src/nav.ts";

test.each([
  ["https://en.wikipedia.org/wiki/Ganymede_(moon)", "https://en.wikipedia.org/wiki/Ganymede_(moon)#Size", true],
  ["https://en.wikipedia.org/wiki/Ganymede_(moon)#Orbit", "https://en.wikipedia.org/wiki/Ganymede_(moon)#Size", true],
  ["https://en.wikipedia.org/wiki/Ganymede_(moon)", "https://en.wikipedia.org/wiki/Ganymede_(moon)", false], // reload
  ["https://en.wikipedia.org/wiki/Ganymede_(moon)", "https://en.wikipedia.org/wiki/Titan_(moon)#Size", false],
  ["https://en.wikipedia.org/w/index.php?a=1", "https://en.wikipedia.org/w/index.php?a=2#x", false],
  [undefined, "https://en.wikipedia.org/#x", false],
])("%s -> %s same document: %s", (current, target, expected) => {
  expect(isSameDocumentNavigation(current, target)).toBe(expected);
});
