/**
 * Module: modules/compliance/ReviewsPanel
 *
 * Scheduled compliance reviews (§17, §18, §28) of one scope: a project's assignment of a standard, or a standard itself
 * (`ReviewsScope`, `reviewsSource.ts`). Full CRUD plus complete; a review can be edited or deleted only while `SCHEDULED`, and
 * completing a recurring review schedules the next cycle, so the review history is every row of the scope, oldest first.
 * - A row's title opens `ReviewDetailPanel` (the full review and, for an assignment's review, its linked evidence); the row's own
 *   actions are one menu.
 * - The project's unified due and overdue listing, spanning these reviews and any review of the standard itself, is
 *   `OutstandingPanel`'s concern; this panel is the per-scope surface, like `ApplicabilityTree`.
 */
import { useState } from "react";

import type { OrgUser, PrincipalRef } from "../../api/types";
import { principalRef, savedPrincipalDisplay } from "../../api/types";
import { ActionMenu } from "../../components/ActionMenu";
import { CellText } from "../../components/CellText";
import { ConfirmDialog } from "../../components/ConfirmDialog";
import { FormGrid, FormGridFull } from "../../components/FormGrid";
import { Modal } from "../../components/Modal";
import { PrincipalBadge } from "../../components/PrincipalBadge";
import { PrincipalFormField } from "../../components/PrincipalFormField";
import { Spinner } from "../../components/Spinner";
import { toErrorMessage, useToast } from "../../context/ToastContext";
import { ReviewDetailPanel } from "./ReviewDetailPanel";
import { reviewsSource, type ReviewsScope } from "./reviewsSource";
import {
  COMPLIANCE_REVIEW_OUTCOME_LABEL,
  COMPLIANCE_REVIEW_SCHEDULE_STATE_LABEL,
  COMPLIANCE_REVIEW_STATUS_LABEL,
  type ComplianceReview,
  type ComplianceReviewOutcome,
} from "./types";
import { Badge } from "../../components/Badge";
import { DateField, TextAreaField, TextField } from "../../components/FormFields";
import { FormActions } from "../../components/FormActions";
import { LabeledSelect } from "../../components/LabeledSelect";
import { useLoadOnChange } from "../../hooks/useLoadOnChange";
import { COMPLIANCE_HELP } from "./help";
import { markdownPlainText } from "../../utils/markdownPlain";

/**
 * @param scope The reviews to list: an assignment's, or a standard's own.
 * @param organizationId The organisation that owns the standard; an organisation group can own a review of either scope.
 * @param orgUsers The organisation's users, for the owner picker.
 */
export function ReviewsPanel({
  scope, organizationId, orgUsers,
}: { scope: ReviewsScope; organizationId: string; orgUsers: OrgUser[] }) {
  const { showToast } = useToast();
  const source = reviewsSource(scope, organizationId);
  const projectId = scope.kind === "project" ? scope.projectId : undefined;
  const scopeKey = scope.kind === "project" ? `project:${scope.projectComplianceId}` : `standard:${scope.standardId}`;
  const emptyText = scope.kind === "project" ? "No reviews scheduled for this assignment yet." : "No reviews scheduled for this standard yet.";
  const [reviews, setReviews] = useState<ComplianceReview[] | null>(null);
  const [creating, setCreating] = useState(false);
  const [editing, setEditing] = useState<ComplianceReview | null>(null);
  const [completing, setCompleting] = useState<ComplianceReview | null>(null);
  const [deleting, setDeleting] = useState<ComplianceReview | null>(null);
  const [opened, setOpened] = useState<ComplianceReview | null>(null);

  async function reload() {
    try {
      setReviews(await source.list());
    } catch (err) {
      showToast(toErrorMessage(err, "Could not load reviews."), "error");
    }
  }

  useLoadOnChange(reload, [scopeKey, organizationId]);

  if (reviews === null) return <Spinner />;

  return (
    <div className="stack">
      <button className="btn btn-primary" style={{ alignSelf: "flex-start" }} onClick={() => setCreating(true)}>
        Schedule review
      </button>
      {reviews.length === 0 ? (
        <p className="text-muted">{emptyText}</p>
      ) : (
        <ul style={{ listStyle: "none", margin: 0, padding: 0 }}>
          {reviews.map((r) => (
            <li key={r.id} className="card stack" style={{ marginBottom: "var(--space-3)", padding: "0.6rem 0.85rem" }}>
              <div className="row" data-stress-row style={{ justifyContent: "space-between", flexWrap: "nowrap" }}>
                <span className="row" style={{ gap: "var(--space-2)", minWidth: 0, flexWrap: "wrap" }}>
                  <button type="button" className="link-button" style={{ fontWeight: 600, minWidth: 0 }} onClick={() => setOpened(r)}>
                    <CellText lines={2}>{r.frequency_label}</CellText>
                  </button>
                  <span>— due {r.next_due_date}</span>
                  {r.schedule_state && <Badge className="badge-after">{COMPLIANCE_REVIEW_SCHEDULE_STATE_LABEL[r.schedule_state]}</Badge>}
                  <Badge className="badge-after">{COMPLIANCE_REVIEW_STATUS_LABEL[r.status]}</Badge>
                </span>
                {r.status === "scheduled" ? (
                  <span style={{ flex: "none" }}>
                    <ActionMenu
                      triggerLabel={`Actions for ${r.frequency_label}`}
                      items={[
                        { label: "Edit", onSelect: () => setEditing(r) },
                        { label: "Complete", onSelect: () => setCompleting(r) },
                        { label: "Delete", danger: true, onSelect: () => setDeleting(r) },
                      ]}
                    />
                  </span>
                ) : (
                  r.outcome && <span className="text-muted" style={{ flex: "none" }}>{COMPLIANCE_REVIEW_OUTCOME_LABEL[r.outcome]}</span>
                )}
              </div>
              <div className="row" style={{ gap: "var(--space-3)", alignItems: "center", fontSize: "0.85rem" }}>
                <span className="text-muted">Owner:</span>
                <PrincipalBadge principal={r.owner} />
                {r.notes && <span className="text-muted">— {markdownPlainText(r.notes)}</span>}
              </div>
            </li>
          ))}
        </ul>
      )}

      {(creating || editing) && (
        <ReviewFormModal
          initial={editing ?? undefined}
          orgUsers={orgUsers}
          organizationId={organizationId}
          projectId={projectId}
          onCancel={() => { setCreating(false); setEditing(null); }}
          onSave={async (values) => {
            try {
              if (editing) {
                await source.update(editing.id, values);
                showToast("Review updated.");
              } else {
                await source.create(values);
                showToast("Review scheduled.");
              }
              setCreating(false);
              setEditing(null);
              await reload();
            } catch (err) {
              showToast(toErrorMessage(err, "Could not save review."), "error");
            }
          }}
        />
      )}

      {completing && (
        <CompleteReviewModal
          onCancel={() => setCompleting(null)}
          onSave={async (values) => {
            try {
              await source.complete(completing.id, values);
              showToast("Review completed.");
              setCompleting(null);
              await reload();
            } catch (err) {
              showToast(toErrorMessage(err, "Could not complete review."), "error");
            }
          }}
        />
      )}

      {deleting && (
        <ConfirmDialog
          title={`Delete "${deleting.frequency_label}"?`}
          message="This review was scheduled by mistake. This cannot be undone."
          confirmLabel="Delete"
          onConfirm={async () => {
            try {
              await source.remove(deleting.id);
              showToast("Review deleted.");
              setDeleting(null);
              await reload();
            } catch (err) {
              showToast(toErrorMessage(err, "Could not delete review."), "error");
            }
          }}
          onCancel={() => setDeleting(null)}
        />
      )}

      {opened && (
        <ReviewDetailPanel
          review={opened}
          source={source}
          projectId={projectId}
          organizationId={organizationId}
          orgUsers={orgUsers}
          onClose={() => setOpened(null)}
          onChanged={reload}
        />
      )}
    </div>
  );
}

function ReviewFormModal({
  initial,
  orgUsers,
  organizationId,
  projectId,
  onCancel,
  onSave,
}: {
  initial?: ComplianceReview;
  orgUsers: OrgUser[];
  organizationId: string;
  projectId?: string;
  onCancel: () => void;
  onSave: (values: { frequency_label: string; recurrence_days: number | null; next_due_date: string; owner: PrincipalRef | null; notes: string }) => void;
}) {
  const [frequencyLabel, setFrequencyLabel] = useState(initial?.frequency_label ?? "");
  const [recurrenceDays, setRecurrenceDays] = useState(initial?.recurrence_days ? String(initial.recurrence_days) : "");
  const [nextDueDate, setNextDueDate] = useState(initial?.next_due_date ?? "");
  const [owner, setOwner] = useState<PrincipalRef | null>(principalRef(initial?.owner));
  const [notes, setNotes] = useState(initial?.notes ?? "");

  return (
    <Modal title={initial ? "Edit review" : "Schedule review"} onClose={onCancel} size="lg">
      <div className="stack">
        <FormGrid minColumn="18rem">
          <FormGridFull>
            <TextField help={COMPLIANCE_HELP.reviewFrequency} required
              label="Frequency / description"
              ariaLabel="Frequency label"
              value={frequencyLabel}
              onChange={setFrequencyLabel}
              placeholder="e.g. Annual security review"
            />
          </FormGridFull>
          <DateField helpNotNeeded required label="Next due date" value={nextDueDate} onChange={setNextDueDate} />
          <TextField help={COMPLIANCE_HELP.complianceReviewRecurrence}
            label="Recurs every (days)"
            value={recurrenceDays}
            onChange={setRecurrenceDays}
            inputProps={{ min: 1, type: "number" }}
          />
          <FormGridFull>
            <PrincipalFormField help={COMPLIANCE_HELP.reviewOwner}
              label="Owner" orgUsers={orgUsers} organizationId={organizationId} projectId={projectId}
              value={owner} display={savedPrincipalDisplay(owner, initial?.owner)} onChange={setOwner} ariaLabel="Review owner"
            />
          </FormGridFull>
          <FormGridFull>
            <TextAreaField markdown="simple" helpNotNeeded label="Notes" value={notes} onChange={setNotes} />
          </FormGridFull>
        </FormGrid>
        <FormActions
          onCancel={onCancel}
          onSave={() =>
            onSave({
              frequency_label: frequencyLabel, recurrence_days: recurrenceDays ? Number(recurrenceDays) : null,
              next_due_date: nextDueDate, owner, notes,
            })}
          saveDisabled={!frequencyLabel.trim() || !nextDueDate}
        />
      </div>
    </Modal>
  );
}

const OUTCOME_OPTIONS: ComplianceReviewOutcome[] = ["satisfactory", "action_required", "unsatisfactory"];

function CompleteReviewModal({
  onCancel,
  onSave,
}: {
  onCancel: () => void;
  onSave: (values: { outcome: ComplianceReviewOutcome; notes: string }) => void;
}) {
  const [outcome, setOutcome] = useState<ComplianceReviewOutcome>("satisfactory");
  const [notes, setNotes] = useState("");

  return (
    <Modal title="Complete review" onClose={onCancel}>
      <div className="stack">
        <LabeledSelect helpNotNeeded
          label="Outcome"
          ariaLabel="Review outcome"
          value={outcome}
          onChange={(next) => setOutcome(next as ComplianceReviewOutcome)}
          options={OUTCOME_OPTIONS.map((opt) => ({ value: opt, label: COMPLIANCE_REVIEW_OUTCOME_LABEL[opt] }))}
          placeholder={null}
        />
        <TextAreaField markdown="simple" helpNotNeeded label="Notes" value={notes} onChange={setNotes} />
        <FormActions onCancel={onCancel} onSave={() => onSave({ outcome, notes })} saveLabel="Complete" />
      </div>
    </Modal>
  );
}
