/**
 * Module: domutils-adapter
 *
 * Serves `domutils` 4 to the packages of the documentation build that are written for `domutils` 3 (cheerio and the
 * selector packages under it, which the site search uses to read the built pages).
 *
 * Design decision: version 4 no longer re-exports the node tests of `domhandler` or `findOneChild`, and nothing else those
 * packages use differs, so this module adds the missing names to the maintained release instead of holding the build on an
 * earlier one.
 *
 * Dependencies: `domutils` (installed as `domutils-current`), `domhandler`.
 */
export * from 'domutils-current';
export {hasChildren, isCDATA, isComment, isDocument, isTag, isText} from 'domhandler';

/**
 * Finds the first node of an array that passes a test, without looking at its descendants.
 *
 * @param {(node: object) => boolean} test The test.
 * @param {object[]} nodes The nodes to look through.
 * @returns {object | undefined} The first match.
 */
export function findOneChild(test, nodes) {
  return nodes.find(test);
}
