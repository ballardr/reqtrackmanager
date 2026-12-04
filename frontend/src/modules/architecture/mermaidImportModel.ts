/**
 * Module: modules/architecture/mermaidImportModel
 *
 * The pure wording of the Mermaid import: the one-line summary of what an import added to the text, and the findings split by
 * kind for the result list.
 *
 * Design: no state and no calls, so the wording is tested apart from the dialog. The counts come from the server, keyed by the
 * record kind (`element`, `connection`, `state`, `transition`, `note`).
 */
import type { MermaidImportFinding, MermaidImportResult } from "./types";

const RECORD_WORD: Record<string, [string, string]> = {
  element: ["element", "elements"],
  connection: ["connection", "connections"],
  state: ["state", "states"],
  transition: ["transition", "transitions"],
  note: ["note", "notes"],
};

const ORDER = ["element", "connection", "state", "transition", "note"];

/** @param counts What the import created, by record kind. @returns "3 elements and 2 connections", or "nothing" when it is empty. */
function things(counts: Record<string, number>): string {
  const parts = ORDER.filter((key) => (counts[key] ?? 0) > 0).map((key) => {
    const [one, many] = RECORD_WORD[key];
    return `${counts[key]} ${counts[key] === 1 ? one : many}`;
  });
  return parts.length ? parts.join(" and ") : "nothing";
}

/** @param result What the import answered. @returns "Added 3 elements and 2 connections to the text from line 12. Preview the changes to check them." */
export function importSummary(result: Pick<MermaidImportResult, "counts" | "first_line">): string {
  return `Added ${things(result.counts)} to the text from line ${result.first_line}. Preview the changes to check them.`;
}

/** @param findings What the import reported. @returns The statements not imported, then the ones imported in another form. */
export function splitFindings(findings: readonly MermaidImportFinding[]): { unsupported: MermaidImportFinding[]; adjusted: MermaidImportFinding[] } {
  return {
    unsupported: findings.filter((finding) => finding.kind === "unsupported"),
    adjusted: findings.filter((finding) => finding.kind === "adjusted"),
  };
}

/** @param count How many findings. @param kind Which kind. @returns "2 statements not imported" or "1 change to what was written". */
export function findingHeading(count: number, kind: MermaidImportFinding["kind"]): string {
  if (kind === "unsupported") return count === 1 ? "1 statement not imported" : `${count} statements not imported`;
  return count === 1 ? "1 change to what was written" : `${count} changes to what was written`;
}
