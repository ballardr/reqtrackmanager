/**
 * Module: testing/lazyEditors
 *
 * A story loader that fetches the Markdown editor code the product downloads on first use (the Visual editor and the
 * equation renderer), before the story renders. A play function waits on the page for a second at most, and on a busy
 * host the first download takes longer than that, so a story that opens one of these declares it:
 * `loaders: [loadMarkdownEditors]`.
 */
export async function loadMarkdownEditors(): Promise<Record<string, never>> {
  await Promise.all([import("../components/VisualMarkdownEditor"), import("../components/MathEquation")]);
  return {};
}
