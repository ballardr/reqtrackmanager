/**
 * Module: components/IssuesButton
 *
 * The one toolbar control for the issues a check found on a record's content (a state machine diagram's validation, a
 * workflow's flow check): a small button whose count badge shows the errors, else the warnings, and a popover listing every
 * issue. An error blocks a move and a warning never does. The issues come from the server's checking function; nothing here
 * works one out.
 * - A row that names a subject selects it (a state or step on the canvas, a row of the outline); an issue about the whole
 *   record is plain text. An empty list says so plainly.
 * - `issues` is `null` before a manual check has run (the button then shows no count and the popover says "Not checked.");
 *   `onCheck` adds the action that runs one.
 * - The open state belongs to the page, so a refused move or another control can open the list, optionally at a subject
 *   (`focusSubject`).
 * - `anchorRef` draws no button: the list opens from another control the page already shows (a status badge that reports the
 *   same problems), for a record whose content can no longer change, so there is nothing to check again.
 * - The help is a tooltip on the button (docs/ux-style-guide.md, "Pattern: help on interactive elements"); the accessible
 *   name begins with the visible word (WCAG 2.5.3); rows are the shared `menu-item` text rows ("Pattern: action menu") and
 *   message text is `CellText`, so a long message never changes the shape of the list.
 *
 * External dependencies: `Badge`, `CellText`, `Popover`, `Tooltip`.
 */
import { type RefObject, useId, useRef } from "react";

import { Badge } from "./Badge";
import { CellText } from "./CellText";
import { Popover } from "./Popover";
import { Tooltip } from "./Tooltip";
import { countIssues, type IssueSeverity, issuesName, plural } from "./issueSummary";

/** One issue as the list draws it. */
export interface IssueRow {
  /** A key unique within the list. */
  key: string;
  severity: IssueSeverity;
  message: string;
  /** What the issue concerns (a state or step identifier); empty or absent for an issue about the whole record. */
  subject?: string;
  /** A short name for the subject shown beside the message (a code the viewer sees); absent when the message names it. */
  subjectLabel?: string;
}

const SEVERITY_LABEL: Record<IssueSeverity, string> = { error: "Error", warning: "Warning" };

/**
 * @param label The button's visible text and the start of its accessible name ("Validation", "Flow check").
 * @param help The tooltip: what the check covers and which issues block.
 * @param groupLabel The accessible name of the list ("Validation issues").
 * @param issues Every issue, errors first; `null` before a manual check has run.
 * @param open Whether the list is open.
 * @param onOpenChange Called with the new open state when the button is pressed or the list closes itself.
 * @param onSelect Called with an issue's subject (never empty) when its row is chosen; the list then closes.
 * @param focusSubject A subject whose rows are marked as current, for a list opened from that subject's own card.
 * @param onCheck Runs the check; shown in the list as a button named `checkLabel`. Absent when the issues are always current.
 * @param checkLabel The check action's name (default "Check again").
 * @param blockingNote A line shown while the list holds an error, saying what the error stops.
 * @param emptyText Said when the check found nothing (default "Nothing to report.").
 * @param anchorRef When given, no button is drawn and the list opens beside this element, which the page's own control
 * fills in; `label` and `help` are then the list's title only.
 */
export function IssuesButton({
  label, help, groupLabel, issues, open, onOpenChange, onSelect, focusSubject = null, onCheck, checkLabel = "Check again",
  blockingNote, emptyText = "Nothing to report.", anchorRef,
}: {
  label: string;
  help: string;
  groupLabel: string;
  issues: readonly IssueRow[] | null;
  open: boolean;
  onOpenChange: (next: boolean) => void;
  onSelect: (subject: string) => void;
  focusSubject?: string | null;
  onCheck?: () => void;
  checkLabel?: string;
  blockingNote?: string;
  emptyText?: string;
  anchorRef?: RefObject<HTMLElement | null>;
}) {
  const triggerRef = useRef<HTMLButtonElement>(null);
  const bubbleId = useId();
  const counts = issues === null ? null : countIssues(issues);
  const badge = counts === null ? null
    : counts.errors > 0 ? <Badge tone="danger">{counts.errors}</Badge>
      : counts.warnings > 0 ? <Badge tone="warning">{counts.warnings}</Badge> : null;

  const trigger = (
    <button
      ref={triggerRef} type="button" className={`btn btn-sm${open ? " btn-marked" : ""}`} aria-label={issuesName(label, counts)}
      aria-haspopup="dialog" aria-expanded={open} aria-describedby={bubbleId} onClick={() => onOpenChange(!open)}
    >
      {label}
      {badge && " "}
      {badge}
    </button>
  );

  return (
    <>
      {anchorRef === undefined && <Tooltip label={help} wrap bubbleId={bubbleId}>{trigger}</Tooltip>}
      {open && (
        <Popover anchorRef={anchorRef ?? triggerRef} fit align="start" title={label} onClose={() => onOpenChange(false)}>
          <div className="stack" role="group" aria-label={groupLabel} style={{ gap: "var(--space-2)", maxWidth: "32rem", minWidth: "min(16rem, 100%)" }}>
            <div className="row" style={{ gap: "var(--space-2)", alignItems: "center", flexWrap: "nowrap" }}>
              {counts !== null && (
                <>
                  <Badge tone={counts.errors > 0 ? "danger" : "muted"}>{plural(counts.errors, "error")}</Badge>
                  <Badge tone={counts.warnings > 0 ? "warning" : "muted"}>{plural(counts.warnings, "warning")}</Badge>
                </>
              )}
              {onCheck && (
                <button type="button" className="btn btn-sm" style={{ flex: "none", marginInlineStart: "auto" }} onClick={onCheck}>
                  {checkLabel}
                </button>
              )}
            </div>
            {issues === null ? (
              <p className="text-muted" style={{ margin: 0 }} role="status">Not checked.</p>
            ) : (
              <>
                {issues.length === 0 && <p className="text-muted" style={{ margin: 0 }} role="status">{emptyText}</p>}
                {blockingNote && (counts?.errors ?? 0) > 0 && <p style={{ margin: 0 }}>{blockingNote}</p>}
                {issues.length > 0 && (
                  <ul style={{ listStyle: "none", margin: 0, padding: 0 }}>
                    {issues.map((issue) => {
                      const content = (
                        <>
                          <span style={{ flex: "none" }}>
                            <Badge tone={issue.severity === "error" ? "danger" : "warning"}>{SEVERITY_LABEL[issue.severity]}</Badge>
                          </span>
                          <span style={{ flex: "1 1 0", minWidth: 0 }}><CellText lines={3}>{issue.message}</CellText></span>
                          {issue.subjectLabel && (
                            <span className="text-muted" style={{ flex: "none", fontSize: "0.8rem" }}>{issue.subjectLabel}</span>
                          )}
                        </>
                      );
                      const current = focusSubject !== null && issue.subject === focusSubject;
                      return (
                        <li key={issue.key} data-stress-row>
                          {issue.subject ? (
                            <button
                              type="button" className="menu-item" aria-current={current ? "true" : undefined}
                              style={current ? { fontWeight: 600 } : undefined}
                              onClick={() => { onSelect(issue.subject!); onOpenChange(false); }}
                            >
                              {content}
                            </button>
                          ) : (
                            <div className="menu-item" style={{ cursor: "default" }}>{content}</div>
                          )}
                        </li>
                      );
                    })}
                  </ul>
                )}
              </>
            )}
          </div>
        </Popover>
      )}
    </>
  );
}
