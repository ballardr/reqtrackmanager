/**
 * Module: vite-plugins/bundleBudget
 *
 * The size limit of the application's JavaScript chunks, and the libraries allowed to exceed it.
 *
 * Responsibilities:
 * - Name each chunk that is over the limit with no exemption, or over its exemption's cap.
 * - Name each exemption that no chunk needs, or whose library is downloaded with the first page.
 *
 * Design decisions:
 * - The limit applies to every chunk. An exemption exists only for a library published as one file that a bundler
 *   cannot divide, loaded on demand, with a cap just above its present size so that growth is noticed.
 * - No imports: `vite.config.ts` applies the rule and a story tests it in the browser.
 */

/** The largest chunk, in bytes, that needs no exemption. */
export const CHUNK_LIMIT = 500_000;

/** A library allowed to exceed `CHUNK_LIMIT`: matched by a path fragment of a module in the chunk. */
export interface BudgetExemption {
  library: string;
  cap: number;
}

/** The libraries published as one file each. */
export const CHUNK_EXEMPTIONS: BudgetExemption[] = [
  // ELK graph layout, fetched only for a Mermaid diagram that asks for it.
  { library: "node_modules/elkjs/", cap: 1_600_000 },
  // The Blockly block editor, fetched only by the report layout designer.
  { library: "node_modules/blockly/", cap: 770_000 },
  // Mermaid's grammar parser, fetched only to draw some diagram kinds.
  { library: "node_modules/@mermaid-js/parser/", cap: 680_000 },
];

/** One built chunk, as the rule needs it. */
export interface BudgetChunk {
  fileName: string;
  /** Size in bytes after minification. */
  size: number;
  moduleIds: string[];
  /** Whether the first page load downloads it. */
  initial: boolean;
}

/**
 * Args:
 *     chunks: Every JavaScript chunk of a build.
 *     exemptions: The libraries allowed to exceed the limit.
 *
 * Returns:
 *     One sentence for each breach; empty when the build is within the budget.
 */
export function budgetProblems(chunks: BudgetChunk[], exemptions: BudgetExemption[] = CHUNK_EXEMPTIONS): string[] {
  const problems: string[] = [];
  const used = new Set<BudgetExemption>();
  for (const chunk of chunks) {
    if (chunk.size <= CHUNK_LIMIT) continue;
    const exemption = exemptions.find((e) => chunk.moduleIds.some((id) => id.includes(e.library)));
    if (!exemption) {
      problems.push(`${chunk.fileName} is ${chunk.size} bytes, over the ${CHUNK_LIMIT} byte limit. Load part of it on demand.`);
      continue;
    }
    used.add(exemption);
    if (chunk.size > exemption.cap) {
      problems.push(`${chunk.fileName} is ${chunk.size} bytes, over the ${exemption.cap} byte cap for ${exemption.library}.`);
    }
    if (chunk.initial) {
      problems.push(`${chunk.fileName} (${exemption.library}) is downloaded with the first page; it must load on demand.`);
    }
  }
  for (const exemption of exemptions) {
    if (!used.has(exemption)) problems.push(`The exemption for ${exemption.library} is not needed by any chunk; remove it.`);
  }
  return problems;
}
