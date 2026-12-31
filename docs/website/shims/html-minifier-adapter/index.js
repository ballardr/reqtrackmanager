/**
 * Module: html-minifier-adapter
 *
 * Stands in for `html-minifier-terser` in the documentation site build (`overrides` in `docs/website/package.json`).
 *
 * Responsibilities:
 * - Export the one function Docusaurus and html-webpack-plugin call, `minify`, from a CommonJS entry.
 *
 * Design decisions:
 * - `html-minifier-terser` has no release without known vulnerabilities; `html-minifier`, the project it derives from,
 *   is maintained and takes the same options. It publishes an ES module entry only, which `require` cannot resolve,
 *   so this module loads it with a dynamic import.
 *
 * External dependencies: `html-minifier`.
 */
'use strict';

/**
 * Minifies an HTML document.
 *
 * @param {string} html The document to minify.
 * @param {object} [options] The options of `html-minifier`.
 * @returns {Promise<string>} The minified document.
 * @throws {Error} When the document cannot be parsed.
 */
async function minify(html, options) {
  const minifier = await import('html-minifier');
  return minifier.minify(html, options);
}

module.exports = {minify};
