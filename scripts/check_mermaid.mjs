/**
 * Parses every ```mermaid block in the repository's Markdown files with the real Mermaid parser and fails, naming the file and
 * line, when one is not valid. The site build does not catch this: Docusaurus draws a diagram in the browser, so a broken one
 * reaches the reader as an error message in the page.
 *
 * Usage: `node scripts/check_mermaid.mjs [file...]` (every tracked or new Markdown file by default). Runs in the CI `docs` job.
 *
 * Mermaid comes from `docs/website/node_modules` (`npm ci` there first). It sanitises label text through DOMPurify, which needs
 * a browser; only the syntax is judged here and nothing is drawn, so the sanitiser is replaced with one that returns its input.
 */
import { execFileSync } from "node:child_process";
import { existsSync, readFileSync } from "node:fs";
import { createRequire } from "node:module";
import { dirname, join } from "node:path";
import { fileURLToPath, pathToFileURL } from "node:url";

const root = join(dirname(fileURLToPath(import.meta.url)), "..");
const mermaidModule = join(root, "docs", "website", "node_modules", "mermaid", "dist", "mermaid.core.mjs");
if (!existsSync(mermaidModule)) {
  console.error("Mermaid is not installed: run `npm ci` in docs/website first.");
  process.exit(2);
}

const purifier = pathToFileURL(createRequire(mermaidModule).resolve("dompurify")).href;
const { default: DOMPurify } = await import(purifier.replace("purify.cjs.js", "purify.es.mjs"));
Object.assign(DOMPurify, { addHook: () => undefined, sanitize: (text) => text });
const { default: mermaid } = await import(pathToFileURL(mermaidModule).href);

const files = process.argv.length > 2
  ? process.argv.slice(2)
  : execFileSync("git", ["ls-files", "-co", "--exclude-standard", "*.md", "*.mdx"], { cwd: root, encoding: "utf8" })
      .split("\n")
      .filter((file) => file && existsSync(join(root, file)))
      .map((file) => join(root, file));

let count = 0;
let failed = 0;
for (const file of files) {
  const text = readFileSync(file, "utf8");
  for (const match of text.matchAll(/^[ \t]*```mermaid[ \t]*\n([\s\S]*?)^[ \t]*```/gm)) {
    count += 1;
    try {
      await mermaid.parse(match[1]);
    } catch (error) {
      failed += 1;
      const line = text.slice(0, match.index).split("\n").length;
      console.error(`${file.replace(`${root}/`, "")}:${line}: ${String(error.message).split("\n").slice(0, 3).join(" | ")}`);
    }
  }
}
console.log(`${count} Mermaid diagrams, ${failed} not valid.`);
process.exit(failed ? 1 : 0);
