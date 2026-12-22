/**
 * Module: modules/compliance/ReviewDetailPanel
 *
 * The full detail of one scheduled compliance review, a `SidePanel` opened from a row of `ReviewsPanel` (style guide "Pattern: entity
 * detail panel": the list stays behind it). It reads the review again from the server on open, so the schedule state and the
 * evidence it shows are current.
 *
 * Responsibilities:
 * - Show the review's schedule, owner, notes and, once completed, its outcome.
 * - For an assignment's review, link and unlink the project's evidence through `EvidenceLinker` (§17's "Notes/evidence
 *   associated with the review"). A standard's own review has no evidence: evidence belongs to a project.
 *
 * Dependencies: `reviewsSource` (the read), `api` (evidence links), `EvidenceLinker`.
 */
import { useState } from "react";

import type { OrgUser } from "../../api/types";
import { Badge } from "../../components/Badge";
import { HeadedSection } from "../../components/HeadedSection";
import { RecordField, RecordPrincipalField } from "../../components/RecordDetailParts";
import { SidePanel } from "../../components/SidePanel";
import { Spinner } from "../../components/Spinner";
import { toErrorMessage, useToast } from "../../context/ToastContext";
import { useLoadOnChange } from "../../hooks/useLoadOnChange";
import * as complianceApi from "./api";
import { EvidenceLinker } from "./EvidenceLinker";
import type { ReviewsSource } from "./reviewsSource";
import {
  COMPLIANCE_REVIEW_OUTCOME_LABEL,
  COMPLIANCE_REVIEW_SCHEDULE_STATE_LABEL,
  COMPLIANCE_REVIEW_STATUS_LABEL,
  type ComplianceEvidence,
  type ComplianceReview,
} from "./types";

/**
 * @param review The row the panel was opened from; shown until the fresh copy loads.
 * @param source The operations of the review's list (`get` re-reads the review).
 * @param projectId The project of an assignment's review, which enables the evidence section; omit for a standard's own review.
 * @param organizationId The organisation of the review, for the owner's display.
 * @param orgUsers The organisation's users, for the owner's display.
 * @param onClose Closes the panel.
 * @param onChanged Called after the evidence links change, so the list behind the panel can refresh.
 */
export function ReviewDetailPanel({
  review, source, projectId, organizationId, orgUsers, onClose, onChanged,
}: {
  review: ComplianceReview;
  source: ReviewsSource;
  projectId?: string;
  organizationId: string;
  orgUsers: OrgUser[];
  onClose: () => void;
  onChanged: () => void | Promise<void>;
}) {
  const { showToast } = useToast();
  const [current, setCurrent] = useState<ComplianceReview>(review);
  const [evidence, setEvidence] = useState<ComplianceEvidence[] | null>(null);

  async function load() {
    try {
      const [fresh, all] = await Promise.all([
        source.get(review.id),
        projectId ? complianceApi.listEvidence(projectId) : Promise.resolve(null),
      ]);
      setCurrent(fresh);
      setEvidence(all);
    } catch (err) {
      showToast(toErrorMessage(err, "Could not load the review."), "error");
    }
  }

  useLoadOnChange(load, [review.id, projectId]);

  async function changeLink(change: () => Promise<unknown>, done: string, failed: string) {
    try {
      await change();
      showToast(done);
      await load();
      await onChanged();
    } catch (err) {
      showToast(toErrorMessage(err, failed), "error");
    }
  }

  const linkedIds = new Set(current.linked_evidence_ids);
  const recurrence = current.recurrence_days ? `Every ${current.recurrence_days} days` : "Does not recur";

  return (
    <SidePanel title={current.frequency_label} onClose={onClose}>
      <div className="stack">
        <div className="row" style={{ gap: "var(--space-2)", flexWrap: "wrap" }}>
          <Badge>{COMPLIANCE_REVIEW_STATUS_LABEL[current.status]}</Badge>
          {current.schedule_state && <Badge>{COMPLIANCE_REVIEW_SCHEDULE_STATE_LABEL[current.schedule_state]}</Badge>}
        </div>
        <RecordField label="Next due date" value={current.next_due_date} />
        <RecordField label="Recurrence" value={recurrence} />
        <RecordPrincipalField
          label="Owner" ariaLabel="Review owner" principal={current.owner} orgUsers={orgUsers}
          organizationId={organizationId} projectId={projectId} readOnly onChange={() => undefined}
        />
        {current.notes && <RecordField label="Notes" value={current.notes} markdown />}
        {current.status === "completed" && (
          <>
            {current.outcome && <RecordField label="Outcome" value={COMPLIANCE_REVIEW_OUTCOME_LABEL[current.outcome]} />}
            {current.completed_at && <RecordField label="Completed" value={new Date(current.completed_at).toLocaleString()} />}
          </>
        )}
        {projectId && (
          <HeadedSection title="Evidence">
            {evidence === null ? (
              <Spinner />
            ) : (
              <EvidenceLinker
                noun="this review"
                linked={evidence.filter((e) => linkedIds.has(e.id))}
                candidates={evidence.filter((e) => !e.is_ended)}
                emptyText="No evidence linked to this review yet."
                onLink={(evidenceId) =>
                  changeLink(() => complianceApi.linkReviewEvidence(projectId, review.id, evidenceId), "Evidence linked.", "Could not link evidence.")}
                onUnlink={(evidenceId) =>
                  changeLink(() => complianceApi.unlinkReviewEvidence(projectId, review.id, evidenceId), "Evidence unlinked.", "Could not unlink evidence.")}
              />
            )}
          </HeadedSection>
        )}
      </div>
    </SidePanel>
  );
}
