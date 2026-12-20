/**
 * Module: components/LinkReviewNote
 *
 * The line under a record's title that says some of its links point to a record that is no longer in force, with a
 * "Review links" action that moves to the record's Links panel, where each link is confirmed, replaced or removed.
 *
 * Responsibilities: draw one warning line from a count; draw nothing for none. The count is the server's
 * (`EndState.links_to_review`), so a record whose link the viewer cannot open still reports it without naming it.
 *
 * Design decisions: the action finds the panel by the id `ArtefactLinksPanel` gives its section, so the header needs no
 * reference to the panel.
 *
 * Dependencies: `i18n/strings`, `Badge`.
 */
import { t } from "../i18n/strings";
import { Badge } from "./Badge";

const strings = t();

/**
 * @param count Links of the record marked for review.
 * @param recordId The record's id, which identifies its Links panel.
 * @returns The note, or `null` when no link waits for review.
 */
export function LinkReviewNote({ count, recordId }: { count: number; recordId: string }) {
  if (count <= 0) return null;
  function show() {
    const panel = document.getElementById(`record-links-${recordId}`);
    if (!panel) return;
    panel.scrollIntoView({ block: "start", behavior: "smooth" });
    panel.focus({ preventScroll: true });
  }
  return (
    <div className="row" style={{ gap: "var(--space-2)", alignItems: "center" }} data-testid="link-review-note">
      <Badge tone="warning">{strings.endState.linksToReview(count)}</Badge>
      <button type="button" className="btn btn-sm" onClick={show}>{strings.endState.reviewLinks}</button>
    </div>
  );
}
