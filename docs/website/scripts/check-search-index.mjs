/**
 * Module: check-search-index
 *
 * Fails the documentation build when the site search has nothing to search.
 *
 * Responsibilities:
 * - Read `build/search-index.json` and check that it holds the titles of at least `MINIMUM_PAGES` pages and some page text.
 *
 * Design decision: the search plugin writes no file, and reports no error, when its settings match no page, so the build
 * succeeds and only a reader who searches finds out. This check runs as part of `npm run build`, so it covers the
 * pipeline, the container images and the published site.
 *
 * External dependencies: none.
 */
import {existsSync, readFileSync} from 'node:fs';

const INDEX = new URL('../build/search-index.json', import.meta.url);
/** Fewer pages than this means the plugin reads only part of the site. */
const MINIMUM_PAGES = 100;

/**
 * Ends the build with a message.
 *
 * @param {string} message What is wrong.
 * @returns {never}
 */
function fail(message) {
  console.error(`Site search: ${message}`);
  process.exit(1);
}

if (!existsSync(INDEX)) {
  fail('build/search-index.json was not written. Check the search plugin settings in docusaurus.config.ts.');
}
// One entry per kind of text, in the plugin's order: titles, headings, descriptions, keywords, content.
const [titles, , , , content] = JSON.parse(readFileSync(INDEX, 'utf8')).map((entry) => entry.documents.length);
if (titles < MINIMUM_PAGES || content === 0) {
  fail(`the index holds ${titles} pages and ${content} passages; at least ${MINIMUM_PAGES} pages are expected.`);
}
console.log(`Site search: ${titles} pages and ${content} passages indexed.`);
