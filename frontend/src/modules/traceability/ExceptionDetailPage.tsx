/**
 * Module: modules/traceability/ExceptionDetailPage
 *
 * One traceability exception as a routed page (`/projects/:projectId/modules/traceability/exceptions/:exceptionId`, the
 * path `module.ts` declares for `artefactPaths`): its record and rule, whether it covers the record today and why not,
 * the reason, the people, the dates and the decision, with the shared tags, activity, evidence and comments. There is no
 * Links panel: an exception takes no links, and names its record and rule itself.
 *
 * Responsibilities:
 * - Offer exactly what the server says the person may do (`actions`): approve as the lifecycle's Promote move; reject,
 *   withdraw, revoke, resubmit, record a review and archive or restore from the actions menu; edit.
 * - Ask for the comment a move needs before sending it.
 *
 * Design decisions: evidence of an approved or archived exception is shown without the upload and remove controls.
 */
import { useEffect, useState } from "react";
import { Link, useParams } from "react-router-dom";

import { Badge } from "../../components/Badge";
import { DetailCard } from "../../components/DetailCard";
import { DetailLayout } from "../../components/DetailLayout";
import { lifecycleSteps } from "../../components/lifecycleSteps";
import { MarkdownView } from "../../components/MarkdownView";
import { PrincipalBadge } from "../../components/PrincipalBadge";
import { RecordActivity } from "../../components/RecordActivity";
import { recordActivityKey } from "../../components/recordActivityKey";
import { RecordField, RecordFieldGroup } from "../../components/RecordDetailParts";
import { RecordDiscussion } from "../../components/RecordDiscussion";
import { RecordHeader } from "../../components/RecordHeader";
import { RecordTags } from "../../components/RecordTags";
import { Spinner } from "../../components/Spinner";
import { useAuth } from "../../context/AuthContext";
import { toErrorMessage, useToast } from "../../context/ToastContext";
import { useApprovalStatus } from "../../hooks/useApprovalStatus";
import { useMutation } from "../../hooks/useMutation";
import { useRecordCode } from "../../hooks/useRecordCode";
import { getArtefactPath } from "../artefactPaths";
import { CommentConfirmDialog } from "../../components/CommentConfirmDialog";
import type { LifecyclePromote } from "../../components/LifecycleTrack";
import { exceptionApi, type ExceptionAction } from "./exceptionApi";
import { ExceptionEditModal } from "./ExceptionFormModal";
import { ExceptionReviewModal } from "./ExceptionReviewModal";
import { EXCEPTION_HELP } from "./help";
import { exceptionListPath } from "./paths";
import { exceptionCoverLabel, EXCEPTION_STATUS_DESCRIPTION, EXCEPTION_STATUS_LABEL, EXCEPTION_STATUS_TONE } from "./types";
import type { ExceptionDetail, ExceptionStatus } from "./types";

const MAIN_PATH: readonly ExceptionStatus[] = ["requested", "approved"];

/** The moves that ask for a comment first, with what each dialog says. */
const MOVES = {
  approve: {
    title: "Approve this exception?", confirm: "Approve", required: false, done: "Exception approved.",
    intro: "The record is then excepted from the rule. Approving your own request needs a comment and is marked as self-approved.",
  },
  reject: { title: "Reject this exception?", confirm: "Reject", required: true, done: "Exception rejected.", intro: "A comment saying why is required." },
  revoke: {
    title: "Revoke this exception?", confirm: "Revoke", required: true, done: "Exception revoked.",
    intro: "The record is no longer excepted from the rule. A comment saying why is required.",
  },
  withdraw: { title: "Withdraw this request?", confirm: "Withdraw", required: false, done: "Request withdrawn.", intro: "It can be requested again." },
  resubmit: { title: "Request this exception again?", confirm: "Request again", required: false, done: "Exception requested again.", intro: "It returns to Requested for a new decision." },
} as const;

type Move = keyof typeof MOVES;

export function ExceptionDetailPage() {
  const { projectId, exceptionId } = useParams<{ projectId: string; exceptionId: string }>();
  const { user } = useAuth();
  const [exception, setException] = useState<ExceptionDetail | null>(null);
  const [move, setMove] = useState<Move | null>(null);
  const [dialog, setDialog] = useState<"edit" | "review" | null>(null);
  const run = useMutation();
  const { showToast } = useToast();
  const recordCode = useRecordCode();
  const [loadError, setLoadError] = useState<string | null>(null);
  const approval = useApprovalStatus(projectId ? { projectId } : null, "traceability_exception", exception?.id, exception?.status);

  useEffect(() => {
    if (!projectId || !exceptionId) return;
    let active = true;
    exceptionApi.get(projectId, exceptionId)
      .then((found) => active && setException(found))
      .catch((err) => active && setLoadError(toErrorMessage(err, "This exception could not be found, or you do not have access to it.")));
    return () => {
      active = false;
    };
  }, [projectId, exceptionId]);

  if (!projectId || !exceptionId) return null;
  if (loadError) return <p className="text-muted">{loadError}</p>;
  if (exception === null) return <Spinner />;

  const recordPath = exception.record.removed ? null : getArtefactPath(exception.record.artefact_type, projectId, exception.record.id);
  const recordName = exception.record.code ? recordCode.label(`${exception.record.code} ${exception.record.label}`) : "Removed record";
  const approved = exception.status === "approved";
  const may = new Set(exception.actions);

  async function act(action: ExceptionAction, success: string, comment = "") {
    if (!projectId || !exceptionId) return;
    await run(async () => setException(await exceptionApi.act(projectId, exceptionId, action, comment)), {
      success, failure: "The exception could not be changed.",
    });
  }

  const promote: LifecyclePromote | undefined = exception.status !== "requested" ? undefined
    : may.has("approve") ? approval.approve("approved", () => setMove("approve"))
    : { to: "approved", blockedReason: approval.blockedReason ?? "You may not approve this exception." };
  const offPath = MAIN_PATH.includes(exception.status) ? undefined : {
    key: exception.status,
    label: EXCEPTION_STATUS_LABEL[exception.status],
    description: EXCEPTION_STATUS_DESCRIPTION[exception.status],
    after: exception.status === "revoked" ? "approved" : "requested",
  };

  return (
    <DetailLayout
      activity={<RecordActivity projectId={projectId} artefactType="traceability_exception" artefactId={exception.id} refreshToken={recordActivityKey(exception)} />}
    >
      <RecordHeader
        recordLabel="Traceability exception"
        title={exception.title}
        code={exception.unique_code}
        copy={{ artefactType: "traceability_exception", code: exception.unique_code, projectId }}
        approval={approval.status}
        tags={<RecordTags projectId={projectId} artefactType="traceability_exception" artefactId={exception.id} />}
        back={{ to: exceptionListPath(projectId), label: "Traceability exceptions" }}
        badges={
          <>
            {exception.rule_changed && <Badge tone="warning">Rule changed since approval</Badge>}
            {exception.is_archived && <Badge tone="muted">Archived</Badge>}
            <Badge tone={exception.covers ? "accent" : "muted"}>{exceptionCoverLabel(exception)}</Badge>
            <Badge tone={EXCEPTION_STATUS_TONE[exception.status]}>{EXCEPTION_STATUS_LABEL[exception.status]}</Badge>
          </>
        }
        subtitle={<>Rule: {exception.rule_name} · Requester: <PrincipalBadge principal={exception.requester} /></>}
        lifecycle={{
          steps: lifecycleSteps(MAIN_PATH, EXCEPTION_STATUS_LABEL, { descriptions: EXCEPTION_STATUS_DESCRIPTION }),
          current: exception.status,
          offPath,
          promote,
        }}
        onEdit={may.has("edit") ? () => setDialog("edit") : undefined}
        actions={[
          may.has("reject") && { label: "Reject", danger: true, onSelect: () => setMove("reject") },
          may.has("withdraw") && { label: "Withdraw", onSelect: () => setMove("withdraw") },
          may.has("revoke") && { label: "Revoke", danger: true, onSelect: () => setMove("revoke") },
          may.has("resubmit") && { label: "Request again", onSelect: () => setMove("resubmit") },
          may.has("review") && { label: "Record a review", onSelect: () => setDialog("review") },
          may.has("archive") && { label: "Archive", onSelect: () => void act("archive", "Exception archived.") },
          may.has("unarchive") && { label: "Restore", onSelect: () => void act("unarchive", "Exception restored.") },
        ]}
      />

      <DetailCard>
        <RecordFieldGroup label="Record" help={EXCEPTION_HELP.record}>
          <span>
            {recordPath ? <Link to={recordPath}>{recordName}</Link> : recordName}
            {" "}<span className="text-muted">({exception.record.artefact_type_label})</span>
          </span>
        </RecordFieldGroup>
        <RecordFieldGroup label="Rule" help={EXCEPTION_HELP.rule}>
          <span>{exception.rule_name}</span>
          {exception.needs_organisation_approval && (
            <span className="text-muted">Enforced by the organisation: only an organisation-level approver may decide.</span>
          )}
        </RecordFieldGroup>
        <RecordFieldGroup label="Cover" help={EXCEPTION_HELP.cover}>
          <span>{exceptionCoverLabel(exception)}</span>
        </RecordFieldGroup>
        <RecordField markdown label="Reason" value={exception.reason} />
      </DetailCard>

      <DetailCard heading="People and dates">
        <RecordFieldGroup label="Requester" help={EXCEPTION_HELP.requester}>
          <PrincipalBadge principal={exception.requester} />
        </RecordFieldGroup>
        <RecordFieldGroup label="Nominated approver" help={EXCEPTION_HELP.approver}>
          <PrincipalBadge principal={exception.approver} />
        </RecordFieldGroup>
        <RecordFieldGroup label="Expiry date" help={EXCEPTION_HELP.expiresOn}>
          <span>{exception.expires_on ?? "No expiry"}</span>
        </RecordFieldGroup>
        <RecordFieldGroup label="Review date" help={EXCEPTION_HELP.reviewDate}>
          <span>{exception.review_date ?? "None scheduled"}</span>
        </RecordFieldGroup>
        {exception.decided_at && (
          <RecordFieldGroup label="Latest decision" helpNotNeeded>
            <span>
              {exception.decided_by_name ?? "Unknown user"}, {new Date(exception.decided_at).toLocaleString()}
            </span>
            {exception.decision_comment && <MarkdownView text={exception.decision_comment} />}
          </RecordFieldGroup>
        )}
      </DetailCard>

      <RecordDiscussion
        api={exceptionApi}
        scopeId={projectId}
        recordId={exception.id}
        noun="exception"
        currentUserId={user?.id}
        attachmentsReadOnly={approved || exception.is_archived || !may.has("edit")}
        attachmentsHint={
          approved ? "This exception is approved; its evidence is fixed."
            : exception.is_archived ? "This exception is archived." : "Only the requester or a Traceability Manager may change the evidence."
        }
      />

      {move && (
        <CommentConfirmDialog
          title={MOVES[move].title} intro={MOVES[move].intro} confirmLabel={MOVES[move].confirm} commentRequired={MOVES[move].required}
          onConfirm={async (comment) => {
            const chosen = move;
            setMove(null);
            await act(chosen, MOVES[chosen].done, comment);
          }}
          onCancel={() => setMove(null)}
        />
      )}
      {dialog === "edit" && (
        <ExceptionEditModal
          projectId={projectId} exception={exception} onClose={() => setDialog(null)}
          onSaved={(saved) => { setException(saved); setDialog(null); }}
        />
      )}
      {dialog === "review" && (
        <ExceptionReviewModal
          current={exception.review_date}
          onSave={async (next, notes) => {
            setException(await exceptionApi.review(projectId, exception.id, next, notes));
            showToast("Review recorded.");
          }}
          onClose={() => setDialog(null)}
        />
      )}
    </DetailLayout>
  );
}
