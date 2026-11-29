/**
 * Module: utils/mathSource
 *
 * The Markdown source of an equation: how one is written, and which TeX cannot be stored as one.
 *
 * Design decisions:
 * - No dependencies. Every form that can insert an equation imports this, so anything imported here is downloaded
 *   with those forms; the editor library stays in `utils/visualMathNode`, which only the visual editor loads.
 */

/**
 * @param tex The TeX of an equation.
 * @param display Whether it is a display equation.
 * @returns The Markdown source of the equation.
 */
export function equationMarkdown(tex: string, display: boolean): string {
  return display ? `$$${tex}$$` : `\\(${tex}\\)`;
}

/**
 * @param tex TeX a person typed for an equation.
 * @param display Whether it is a display equation.
 * @returns Why it cannot be stored as an equation, or null when it can: it is empty, holds the closing delimiter
 *   (which would end the equation early) or holds a blank line (which would end the paragraph).
 */
export function mathProblem(tex: string, display: boolean): "empty" | "delimiter" | "blank-line" | null {
  if (!tex.trim()) return "empty";
  const close = display ? "$$" : "\\)";
  if (tex.includes(close)) return "delimiter";
  if (/\n\s*\n/.test(tex)) return "blank-line";
  return null;
}
