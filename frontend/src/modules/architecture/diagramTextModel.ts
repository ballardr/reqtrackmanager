/**
 * Module: modules/architecture/diagramTextModel
 *
 * The pure helpers of the diagram Text tab: the draft a person edits, the one-line summary of a set of changes, the
 * problems a preview found as list rows, and the removals an apply needs confirmed.
 *
 * Design: no state and no calls here, so the wording of a summary is tested apart from the screen. A summary is built from
 * the server's `counts` (`action:record_type`), in the order create, update, delete, take off the diagram.
 */
import type { TextProblem } from "../../components/TextProblemList";
import {
  DIAGRAM_TEXT_ACTION_LABEL, DIAGRAM_TEXT_RECORD_LABEL, type DiagramTextAction, type DiagramTextChange, type DiagramTextIssue,
  type DiagramTextRecordType,
} from "./types";

/** The text being edited, the stored text it started from and the diagram `version` that text was read at. */
export interface DiagramTextDraft {
  text: string;
  base: string;
  version: number;
}

const ORDER: DiagramTextAction[] = ["create", "update", "remove", "unplace"];

const FUTURE_VERB: Record<DiagramTextAction, string> = {
  create: "create",
  update: "update",
  remove: "delete",
  unplace: "take off the diagram",
};

const PAST_VERB: Record<DiagramTextAction, string> = {
  create: "created",
  update: "updated",
  remove: "deleted",
  unplace: "taken off the diagram",
};

/** @param draft The draft. @returns Whether the text differs from the stored text it started from. */
export function isDraftChanged(draft: DiagramTextDraft | null): boolean {
  return draft !== null && draft.text !== draft.base;
}

/**
 * @param counts The server's counts, keyed `action:record_type`.
 * @param verbs The wording of each action (`FUTURE_VERB` or `PAST_VERB`).
 * @returns The parts of a summary in a fixed order, such as `["create 2 elements", "update 1 connection"]`.
 */
function parts(counts: Record<string, number>, verbs: Record<DiagramTextAction, string>): string[] {
  const out: string[] = [];
  for (const action of ORDER) {
    const things = Object.entries(counts)
      .filter(([key]) => key.startsWith(`${action}:`))
      .map(([key, n]) => {
        const label = DIAGRAM_TEXT_RECORD_LABEL[key.slice(action.length + 1) as DiagramTextRecordType]?.toLowerCase() ?? "records";
        return `${n} ${label}${n === 1 ? "" : "s"}`;
      });
    if (things.length) out.push(`${verbs[action]} ${things.join(", ")}`);
  }
  return out;
}

/** @param counts What a preview counted. @returns "This text will create 2 elements and update 1 connection." or the no-change sentence. */
export function previewSummary(counts: Record<string, number>): string {
  const list = parts(counts, FUTURE_VERB);
  return list.length ? `This text will ${list.join(" and ")}.` : "This text makes no change.";
}

/** @param counts What an apply counted. @returns "Text applied: created 2 elements and updated 1 connection." */
export function appliedSummary(counts: Record<string, number>): string {
  const list = parts(counts, PAST_VERB);
  return list.length ? `Text applied: ${list.join(" and ")}.` : "Text applied; nothing changed.";
}

/** @param issues A preview's issues. @param severity Which kind to keep. @returns Them as list rows (a whole-text issue has line 0). */
export function problemRows(issues: readonly DiagramTextIssue[], severity: DiagramTextIssue["severity"]): TextProblem[] {
  return issues.filter((issue) => issue.severity === severity).map((issue) => ({
    line: issue.line, column: issue.column > 0 ? issue.column : null, message: issue.message,
  }));
}

/** @param changes A preview's changes. @returns The ones that delete a record, which an apply needs confirmed. */
export function removals(changes: readonly DiagramTextChange[]): DiagramTextChange[] {
  return changes.filter((change) => change.destructive);
}

/** @param change One change. @returns Its action as a person reads it ("Take off diagram", "Delete"). */
export function actionLabel(change: DiagramTextChange): string {
  return DIAGRAM_TEXT_ACTION_LABEL[change.action];
}
