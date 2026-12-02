/**
 * Module: testing/whenPresent
 *
 * Waits for something to appear on the page with no time limit of its own. A play function's `findBy` queries give up
 * after a second, which code fetched on first use (a lazily loaded editor or module card) can exceed on a busy host;
 * the wait here is on the element appearing, and the test's own time limit still applies.
 */

/**
 * @param root The element whose subtree is watched.
 * @param find Returns what is awaited, or null while it is absent.
 * @returns What `find` first returned that was not null.
 */
export function whenPresent<T>(root: Node, find: () => T | null): Promise<T> {
  return new Promise((resolve) => {
    const now = find();
    if (now !== null) {
      resolve(now);
      return;
    }
    const observer = new MutationObserver(() => {
      const found = find();
      if (found === null) return;
      observer.disconnect();
      resolve(found);
    });
    observer.observe(root, { childList: true, subtree: true, attributes: true, characterData: true });
  });
}
