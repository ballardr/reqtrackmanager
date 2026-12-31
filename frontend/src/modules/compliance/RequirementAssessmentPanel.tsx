/**
 * Module: modules/compliance/RequirementAssessmentPanel
 *
 * The per-requirement detail workspace opened from `ApplicabilityTree`, a `SidePanel` (style guide "Pattern: entity detail
 * panel": full detail without leaving the tree behind it, never a `Modal`). It covers §21's drill-down for one requirement:
 * Applicability (§9), Assessment (§10, §16), Required Actions (§6), Evidence (§13), Approval and Sign-off (§12) and history.
 * - Mandatory-justification rules here only disable Save until filled; the backend enforces them
 *   (`project_router.py::update_requirement_applicability` and `update_requirement_assessment` return 400), and any 400 still
 *   surfaces as a toast.
 * - Evidence is linked through `EvidenceLinker`, for the requirement and, in its own group, for each required action.
 * - Evidence: besides linking existing evidence, "Upload new evidence" reuses `EvidenceFormModal` to create an `Evidence`
 *   record, links it to this assessment, then reuses `FileAttachmentList` and `ResourcePickerModal` (as `EvidenceDetailPage.tsx`
 *   does) to attach the file. The create form stages files before save, so `createAndLinkEvidence` uploads them in the same
 *   step and shows the follow-up "Attach files" modal only when none were staged.
 */
import { FolderOpen } from "lucide-react";
import { useState } from "react";

import { api } from "../../api/client";
import type { FileAsset, OrgUser, PrincipalRef } from "../../api/types";
import { activityActionLabel, principalRef } from "../../api/types";
import { PrincipalPicker } from "../../components/PrincipalPicker";
import { FileAttachmentList } from "../../components/FileAttachmentList";
import { FormActions } from "../../components/FormActions";
import { Modal } from "../../components/Modal";
import { ResourcePickerModal } from "../../components/ResourcePickerModal";
import { ArtefactLinksPanel } from "../../components/ArtefactLinksPanel";
import { SidePanel } from "../../components/SidePanel";
import { Spinner } from "../../components/Spinner";
import { toErrorMessage, useToast } from "../../context/ToastContext";
import * as complianceApi from "./api";
import { ApplicabilityBadge } from "./ApplicabilityBadge";
import { EvidenceFormModal } from "./EvidenceFormModals";
import { EvidenceLinker } from "./EvidenceLinker";
import {
  COMPLIANCE_APPLICABILITY_LABEL,
  COMPLIANCE_APPROVAL_STATE_LABEL,
  COMPLIANCE_STATUS_LABEL,
  type ComplianceApplicability,
  type ComplianceAuditEvent,
  type ComplianceEvidence,
  type ComplianceRequiredAction,
  type ComplianceRequiredActionAssessment,
  type ComplianceRequirementNode,
  type ComplianceStatus,
  type ProjectComplianceRequirement,
  userDisplayName,
} from "./types";
import { TextAreaField } from "../../components/FormFields";
import { LabeledSelect } from "../../components/LabeledSelect";
import { useResetOnChange } from "../../hooks/useResetOnChange";
import { useEndStateActions } from "../../hooks/useEndStateActions";
import { useLoadOnChange } from "../../hooks/useLoadOnChange";
import { COMPLIANCE_HELP } from "./help";
import { MarkdownView } from "../../components/MarkdownView";
import { markdownPlainText } from "../../utils/markdownPlain";

const APPLICABILITY_OPTIONS: ComplianceApplicability[] = ["applicable", "not_applicable"];
const STATUS_OPTIONS: ComplianceStatus[] = [
  "not_started", "in_progress", "compliant", "non_compliant", "blocked", "pending_review", "rejected",
];

export function RequirementAssessmentPanel({
  orgId,
  projectId,
  standardId,
  versionId,
  projectComplianceId,
  requirement,
  pcr,
  orgUsers,
  onClose,
  onChanged,
}: {
  orgId: string;
  projectId: string;
  standardId: string;
  versionId: string;
  projectComplianceId: string;
  requirement: ComplianceRequirementNode;
  pcr: ProjectComplianceRequirement;
  orgUsers: OrgUser[];
  onClose: () => void;
  onChanged: () => void;
}) {
  const { showToast } = useToast();
  const endActions = useEndStateActions({
    artefactType: "project_compliance_requirement", recordId: pcr.id, projectId, onChanged,
    stateLabels: COMPLIANCE_APPROVAL_STATE_LABEL, refreshKey: pcr.approval_state,
  }, "Assessment");

  const [applicability, setApplicability] = useState<ComplianceApplicability>(pcr.explicit_applicability ?? "applicable");
  const [applicabilityJustification, setApplicabilityJustification] = useState(pcr.justification);
  const [status, setStatus] = useState<ComplianceStatus>(pcr.compliance_status);
  const [statusJustification, setStatusJustification] = useState(pcr.justification);
  const [notes, setNotes] = useState(pcr.notes);
  const [decisionNote, setDecisionNote] = useState("");
  const [rejecting, setRejecting] = useState(false);
  // The required-action assessment whose Links panel is expanded (one at a time).
  const [linksOpenFor, setLinksOpenFor] = useState<string | null>(null);

  const [actionDefs, setActionDefs] = useState<ComplianceRequiredAction[] | null>(null);
  const [assessments, setAssessments] = useState<ComplianceRequiredActionAssessment[] | null>(null);
  const [linkedEvidence, setLinkedEvidence] = useState<ComplianceEvidence[] | null>(null);
  const [projectEvidence, setProjectEvidence] = useState<ComplianceEvidence[] | null>(null);
  const [history, setHistory] = useState<ComplianceAuditEvent[] | null>(null);
  const [showHistory, setShowHistory] = useState(false);

  const [creatingEvidence, setCreatingEvidence] = useState(false);
  const [newEvidence, setNewEvidence] = useState<{ evidence: ComplianceEvidence; files: FileAsset[] } | null>(null);
  const [showNewEvidenceResourcePicker, setShowNewEvidenceResourcePicker] = useState(false);

  async function reloadRequiredActions() {
    const [defs, rows] = await Promise.all([
      complianceApi.listRequiredActions(orgId, standardId, versionId, requirement.id),
      complianceApi.listRequiredActionAssessments(projectId, projectComplianceId, pcr.id),
    ]);
    setActionDefs(defs);
    setAssessments(rows);
  }

  async function reloadEvidence() {
    const [linked, all] = await Promise.all([
      complianceApi.listRequirementEvidence(projectId, projectComplianceId, pcr.id),
      complianceApi.listEvidence(projectId),
    ]);
    setLinkedEvidence(linked);
    setProjectEvidence(all);
  }

  useResetOnChange([pcr.id], () => {
    setApplicability(pcr.explicit_applicability ?? "applicable");
    setApplicabilityJustification(pcr.justification);
    setStatus(pcr.compliance_status);
    setStatusJustification(pcr.justification);
    setNotes(pcr.notes);
    setDecisionNote("");
    setHistory(null);
    setShowHistory(false);
  });

  useLoadOnChange(() => {
    reloadRequiredActions().catch((err) => showToast(toErrorMessage(err, "Could not load required actions."), "error"));
    reloadEvidence().catch((err) => showToast(toErrorMessage(err, "Could not load evidence."), "error"));
  }, [pcr.id]);

  async function loadHistory() {
    setShowHistory(true);
    if (history !== null) return;
    try {
      setHistory(await complianceApi.getRequirementHistory(projectId, projectComplianceId, pcr.id));
    } catch (err) {
      showToast(toErrorMessage(err, "Could not load history."), "error");
    }
  }

  async function saveApplicability() {
    try {
      await complianceApi.updateRequirementApplicability(projectId, projectComplianceId, pcr.id, {
        applicability, justification: applicabilityJustification,
      });
      showToast("Applicability updated.");
      onChanged();
    } catch (err) {
      showToast(toErrorMessage(err, "Could not update applicability."), "error");
    }
  }

  async function saveAssessment() {
    try {
      await complianceApi.updateRequirementAssessment(projectId, projectComplianceId, pcr.id, {
        compliance_status: status, justification: statusJustification, notes,
      });
      showToast("Assessment updated.");
      onChanged();
    } catch (err) {
      showToast(toErrorMessage(err, "Could not update assessment."), "error");
    }
  }

  async function submitForApproval() {
    try {
      await complianceApi.submitRequirementForApproval(projectId, projectComplianceId, pcr.id);
      showToast("Submitted for approval.");
      onChanged();
    } catch (err) {
      showToast(toErrorMessage(err, "Could not submit for approval."), "error");
    }
  }

  async function approve() {
    try {
      await complianceApi.approveRequirement(projectId, projectComplianceId, pcr.id, decisionNote);
      showToast("Approved.");
      setDecisionNote("");
      onChanged();
    } catch (err) {
      showToast(toErrorMessage(err, "Could not approve."), "error");
    }
  }

  async function reject() {
    try {
      await complianceApi.rejectRequirement(projectId, projectComplianceId, pcr.id, decisionNote);
      showToast("Rejected.");
      setDecisionNote("");
      setRejecting(false);
      onChanged();
    } catch (err) {
      showToast(toErrorMessage(err, "Could not reject."), "error");
    }
  }

  async function toggleActionComplete(assessment: ComplianceRequiredActionAssessment) {
    try {
      if (assessment.is_completed) {
        await complianceApi.uncompleteRequiredActionAssessment(projectId, projectComplianceId, pcr.id, assessment.id);
      } else {
        await complianceApi.completeRequiredActionAssessment(projectId, projectComplianceId, pcr.id, assessment.id);
      }
      await reloadRequiredActions();
    } catch (err) {
      showToast(toErrorMessage(err, "Could not update required action."), "error");
    }
  }

  async function updateActionAssignee(assessment: ComplianceRequiredActionAssessment, assignee: PrincipalRef | null) {
    try {
      await complianceApi.updateRequiredActionAssessment(projectId, projectComplianceId, pcr.id, assessment.id, {
        assignee, due_date: assessment.due_date, notes: assessment.notes,
      });
      await reloadRequiredActions();
    } catch (err) {
      showToast(toErrorMessage(err, "Could not update assignee."), "error");
    }
  }

  async function updateActionDueDate(assessment: ComplianceRequiredActionAssessment, dueDate: string) {
    try {
      await complianceApi.updateRequiredActionAssessment(projectId, projectComplianceId, pcr.id, assessment.id, {
        assignee: principalRef(assessment.assignee), due_date: dueDate || null, notes: assessment.notes,
      });
      await reloadRequiredActions();
    } catch (err) {
      showToast(toErrorMessage(err, "Could not update due date."), "error");
    }
  }

  async function linkEvidence(evidenceId: string) {
    try {
      await complianceApi.linkEvidenceToRequirement(projectId, evidenceId, pcr.id);
      showToast("Evidence linked.");
      await reloadEvidence();
    } catch (err) {
      showToast(toErrorMessage(err, "Could not link evidence."), "error");
    }
  }

  async function unlinkEvidence(evidenceId: string) {
    try {
      await complianceApi.unlinkEvidenceFromRequirement(projectId, evidenceId, pcr.id);
      showToast("Evidence unlinked.");
      await reloadEvidence();
    } catch (err) {
      showToast(toErrorMessage(err, "Could not unlink evidence."), "error");
    }
  }

  async function linkActionEvidence(assessmentId: string, evidenceId: string) {
    try {
      await complianceApi.linkEvidenceToActionAssessment(projectId, evidenceId, assessmentId);
      showToast("Evidence linked.");
      await reloadEvidence();
    } catch (err) {
      showToast(toErrorMessage(err, "Could not link evidence."), "error");
    }
  }

  async function unlinkActionEvidence(assessmentId: string, evidenceId: string) {
    try {
      await complianceApi.unlinkEvidenceFromActionAssessment(projectId, evidenceId, assessmentId);
      showToast("Evidence unlinked.");
      await reloadEvidence();
    } catch (err) {
      showToast(toErrorMessage(err, "Could not unlink evidence."), "error");
    }
  }

  async function createAndLinkEvidence(
    values: {
      title: string; description: string; issuing_organisation: string | null; issued_date: string | null;
      expiry_date?: string | null; notes: string;
    },
    files: File[]
  ) {
    try {
      const created = await complianceApi.createEvidence(projectId, values);
      await complianceApi.linkEvidenceToRequirement(projectId, created.id, pcr.id);
      setCreatingEvidence(false);
      if (files.length > 0) {
        for (const file of files) {
          await complianceApi.uploadEvidenceAttachment(projectId, created.id, file);
        }
        showToast("Evidence created, linked, and file(s) attached.");
      } else {
        showToast("Evidence created and linked — attach a file below.");
        setNewEvidence({ evidence: created, files: [] });
      }
      await reloadEvidence();
    } catch (err) {
      showToast(toErrorMessage(err, "Could not create evidence."), "error");
    }
  }

  const openEvidence = (projectEvidence ?? []).filter((e) => !e.is_ended);

  return (
    <SidePanel
      title={`${requirement.reference ? `${requirement.reference} — ` : ""}${requirement.name}`}
      onClose={onClose}
    >
      <div className="stack" data-form-conformance-ok="a detail panel whose sections (applicability, assessment, links, approval) each save on their own button">
        {requirement.description && <MarkdownView className="text-muted" text={requirement.description} />}

        <section className="stack">
          <h3 style={{ margin: 0 }}>Applicability</h3>
          <div className="row" style={{ alignItems: "center", gap: "var(--space-3)" }}>
            <span>Effective:</span>
            <ApplicabilityBadge pcr={pcr} />
          </div>
          <LabeledSelect help={COMPLIANCE_HELP.complianceApplicability}
            label="Set applicability"
            ariaLabel="Applicability"
            value={applicability}
            onChange={(next) => setApplicability(next as ComplianceApplicability)}
            options={APPLICABILITY_OPTIONS.map((opt) => ({ value: opt, label: COMPLIANCE_APPLICABILITY_LABEL[opt] }))}
            placeholder={null}
          />
          {applicability === "not_applicable" && (
            <TextAreaField markdown="simple" helpNotNeeded
              required
              label="Justification"
              value={applicabilityJustification}
              onChange={setApplicabilityJustification}
              rows={2}
            />
          )}
          <button
            className="btn btn-primary" style={{ alignSelf: "flex-start" }}
            disabled={applicability === "not_applicable" && !applicabilityJustification.trim()}
            onClick={saveApplicability}
          >
            Update applicability
          </button>
        </section>

        {pcr.effective_applicability === "applicable" && (
          <section className="stack">
            <h3 style={{ margin: 0 }}>Assessment</h3>
            <LabeledSelect help={COMPLIANCE_HELP.complianceStatus}
              label="Compliance status"
              value={status}
              onChange={(next) => setStatus(next as ComplianceStatus)}
              options={STATUS_OPTIONS.map((opt) => ({ value: opt, label: COMPLIANCE_STATUS_LABEL[opt] }))}
              placeholder={null}
            />
            {status === "non_compliant" && (
              <TextAreaField markdown="simple" helpNotNeeded
                required
                label="Justification"
                value={statusJustification}
                onChange={setStatusJustification}
                rows={2}
              />
            )}
            <TextAreaField markdown="simple" helpNotNeeded label="Notes" value={notes} onChange={setNotes} />
            <button
              className="btn btn-primary" style={{ alignSelf: "flex-start" }}
              disabled={status === "non_compliant" && !statusJustification.trim()}
              onClick={saveAssessment}
            >
              Update assessment
            </button>
            {pcr.assessed_at && (
              <p className="text-muted" style={{ margin: 0, fontSize: "0.85rem" }}>
                Last assessed {new Date(pcr.assessed_at).toLocaleString()} by {userDisplayName(orgUsers, pcr.assessed_by)}
              </p>
            )}
          </section>
        )}

        <section className="stack">
          <h3 style={{ margin: 0 }}>Required actions</h3>
          {actionDefs === null || assessments === null ? (
            <Spinner />
          ) : assessments.length === 0 ? (
            <p className="text-muted" style={{ margin: 0 }}>No required actions for this requirement.</p>
          ) : (
            <ul style={{ listStyle: "none", margin: 0, padding: 0 }}>
              {assessments.map((assessment) => {
                const def = actionDefs.find((d) => d.id === assessment.required_action_id);
                return (
                  <li key={assessment.id} className="stack" style={{ borderBottom: "1px solid var(--color-border)", padding: "var(--space-2) 0" }}>
                    <div className="row" style={{ justifyContent: "space-between" }}>
                      <span>
                        {def?.name ?? "Required action"}
                        {def?.is_mandatory && <span className="text-muted"> (mandatory)</span>}
                      </span>
                      <label className="checkbox-label" style={{ gap: "0.3rem" }}>
                        <input type="checkbox" checked={assessment.is_completed} onChange={() => toggleActionComplete(assessment)} />
                        Completed
                      </label>
                    </div>
                    <div className="row" style={{ gap: "var(--space-3)", flexWrap: "wrap" }}>
                      <div className="stack" style={{ gap: "0.2rem" }}>
                        <span className="text-muted" style={{ fontSize: "0.8rem" }}>Assignee</span>
                        <PrincipalPicker
                          orgUsers={orgUsers}
                          organizationId={orgId}
                          projectId={projectId}
                          value={principalRef(assessment.assignee)}
                          display={assessment.assignee}
                          onChange={(principal) => updateActionAssignee(assessment, principal)}
                          ariaLabel={`Assignee for ${def?.name ?? "required action"}`}
                        />
                      </div>
                      <label className="row" style={{ gap: "0.3rem" }}>
                        <span className="text-muted" style={{ fontSize: "0.8rem" }}>Due date</span>
                        <input
                          className="input" type="date" value={assessment.due_date ?? ""}
                          onChange={(e) => updateActionDueDate(assessment, e.target.value)}
                          aria-label={`Due date for ${def?.name ?? "required action"}`}
                        />
                      </label>
                      <button
                        className="btn"
                        aria-expanded={linksOpenFor === assessment.id}
                        onClick={() => setLinksOpenFor(linksOpenFor === assessment.id ? null : assessment.id)}
                      >
                        Links
                      </button>
                    </div>
                    <EvidenceLinker
                      noun={`required action ${def?.name ?? ""}`.trim()}
                      linked={(projectEvidence ?? []).filter((e) => e.linked_required_action_assessment_ids.includes(assessment.id))}
                      candidates={openEvidence}
                      emptyText="No evidence linked to this required action yet."
                      onLink={(evidenceId) => linkActionEvidence(assessment.id, evidenceId)}
                      onUnlink={(evidenceId) => unlinkActionEvidence(assessment.id, evidenceId)}
                    />
                    {linksOpenFor === assessment.id && (
                      <ArtefactLinksPanel
                        projectId={projectId}
                        artefactType="compliance_required_action_assessment"
                        artefactId={assessment.id}
                      />
                    )}
                  </li>
                );
              })}
            </ul>
          )}
        </section>

        <section className="stack">
          <h3 style={{ margin: 0 }}>Evidence</h3>
          {linkedEvidence === null ? (
            <Spinner />
          ) : (
            <EvidenceLinker
              noun="this requirement"
              linked={linkedEvidence}
              candidates={openEvidence}
              onLink={linkEvidence}
              onUnlink={unlinkEvidence}
              extra={<button className="btn" onClick={() => setCreatingEvidence(true)}>Upload new evidence</button>}
            />
          )}
        </section>

        <section className="stack">
          <h3 style={{ margin: 0 }}>Approval / sign-off</h3>
          <p style={{ margin: 0 }}>Current state: <strong>{COMPLIANCE_APPROVAL_STATE_LABEL[pcr.approval_state]}</strong></p>
          {pcr.approval_state === "assessed" && (
            <button className="btn btn-primary" style={{ alignSelf: "flex-start" }} onClick={submitForApproval}>
              Submit for approval
            </button>
          )}
          {pcr.approval_state === "pending_approval" && (
            <div className="stack">
              <TextAreaField markdown="simple" helpNotNeeded
                label="Decision note"
                hint="Required to reject."
                value={decisionNote}
                onChange={setDecisionNote}
                rows={2}
              />
              <div className="row">
                <button className="btn btn-primary" onClick={approve}>Approve</button>
                <button className="btn btn-danger" onClick={() => setRejecting(true)}>Reject</button>
              </div>
            </div>
          )}
          {endActions.items.length > 0 && (
            <div className="row">
              {endActions.items.map((item) => (
                <button key={item.key} className={item.danger ? "btn btn-danger" : "btn"} onClick={item.onSelect}>{item.label}</button>
              ))}
            </div>
          )}
          {endActions.dialog}
          {pcr.approval_decided_at && (
            <p className="text-muted" style={{ margin: 0, fontSize: "0.85rem" }}>
              Decided {new Date(pcr.approval_decided_at).toLocaleString()} by {userDisplayName(orgUsers, pcr.approval_decided_by)}
              {pcr.decision_note && ` — "${markdownPlainText(pcr.decision_note)}"`}
            </p>
          )}
        </section>

        <section className="stack">
          <button className="btn" style={{ alignSelf: "flex-start" }} onClick={loadHistory}>
            {showHistory ? "Refresh history" : "Show history"}
          </button>
          {showHistory && (
            history === null ? (
              <Spinner />
            ) : history.length === 0 ? (
              <p className="text-muted" style={{ margin: 0 }}>No history yet.</p>
            ) : (
              <ul style={{ listStyle: "none", margin: 0, padding: 0, fontSize: "0.85rem" }}>
                {history.map((h) => (
                  <li key={h.id} style={{ borderBottom: "1px solid var(--color-border)", padding: "0.3rem 0" }}>
                    <span className="text-muted">{new Date(h.created_at).toLocaleString()}</span>{" "}
                    — {userDisplayName(orgUsers, h.actor_id)} — {activityActionLabel(h.action)}
                  </li>
                ))}
              </ul>
            )
          )}
        </section>

        <ArtefactLinksPanel projectId={projectId} artefactType="project_compliance_requirement" artefactId={pcr.id} />
      </div>

      {creatingEvidence && (
        <EvidenceFormModal onCancel={() => setCreatingEvidence(false)} onSave={createAndLinkEvidence} />
      )}

      {newEvidence && (
        <Modal title={`Attach files to "${newEvidence.evidence.title}"`} onClose={() => setNewEvidence(null)}>
          <div className="stack">
            <FileAttachmentList
              files={newEvidence.files}
              onUpload={async (file) => {
                const asset = await complianceApi.uploadEvidenceAttachment(projectId, newEvidence.evidence.id, file);
                setNewEvidence((prev) => prev && { ...prev, files: [...prev.files, asset] });
              }}
              onRemove={async (fileId) => {
                await complianceApi.unlinkEvidenceFile(projectId, newEvidence.evidence.id, fileId);
                setNewEvidence((prev) => prev && { ...prev, files: prev.files.filter((f) => f.id !== fileId) });
              }}
            />
            <button className="btn" style={{ alignSelf: "flex-start" }} onClick={() => setShowNewEvidenceResourcePicker(true)}>
              <FolderOpen /> Link from shared resources
            </button>
            {/* toolbar-row-ok: closes the dialog */}
            <div className="row" style={{ justifyContent: "flex-end" }}>
              <button className="btn btn-primary" onClick={() => setNewEvidence(null)}>Done</button>
            </div>
          </div>
        </Modal>
      )}

      {showNewEvidenceResourcePicker && newEvidence && (
        <ResourcePickerModal
          title="Link from shared resources"
          sources={[
            { id: "org-resources", label: "Organisation shared resources", loadFiles: () => api.get<FileAsset[]>(`/api/v1/orgs/${orgId}/resources`) },
          ]}
          onClose={() => setShowNewEvidenceResourcePicker(false)}
          onAttach={async (fileIds) => {
            for (const fileId of fileIds) {
              const asset = await complianceApi.linkEvidenceOrgResource(projectId, newEvidence.evidence.id, fileId);
              setNewEvidence((prev) =>
                prev && (prev.files.some((f) => f.id === asset.id) ? prev : { ...prev, files: [...prev.files, asset] })
              );
            }
            setShowNewEvidenceResourcePicker(false);
          }}
        />
      )}

      {rejecting && (
        <Modal title="Reject this assessment?" onClose={() => setRejecting(false)}>
          <div className="stack">
            <TextAreaField markdown="simple" helpNotNeeded required label="Decision note" value={decisionNote} onChange={setDecisionNote} rows={3} />
            <FormActions
              onCancel={() => setRejecting(false)} onSave={reject} saveLabel="Reject" saveTone="danger"
              saveDisabled={!decisionNote.trim()}
            />
          </div>
        </Modal>
      )}
    </SidePanel>
  );
}
