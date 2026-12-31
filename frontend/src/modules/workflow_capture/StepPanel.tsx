/**
 * Module: modules/workflow_capture/StepPanel
 *
 * One step beside its workflow's page: its type, pool, lane, stage, the workflow it calls and its description, and in a
 * project its tags, places, links and comments. A step has no page of its own, so this is where its address leads.
 *
 * Design decisions:
 * - The panel shows the fields as text, or, where the viewer may change the step, the fields of `StepSettings` (`editing`).
 * - An organisation's page shows no tags, links or comments: they belong to a project.
 *
 * External dependencies: `SidePanel`, `RecordTags`, `ArtefactLinksPanel`, `ArtefactCommentsSection`.
 */
import type { ReactNode } from "react";

import type { RecordComment } from "../../api/recordComments";
import { ArtefactCommentsSection } from "../../components/ArtefactCommentsSection";
import { ArtefactLinksPanel } from "../../components/ArtefactLinksPanel";
import { HeadedSection } from "../../components/HeadedSection";
import { MarkdownView } from "../../components/MarkdownView";
import { RecordFieldGroup } from "../../components/RecordDetailParts";
import { RecordTags } from "../../components/RecordTags";
import { SidePanel } from "../../components/SidePanel";
import { useAuth } from "../../context/AuthContext";
import { useRecordComments } from "../../hooks/useRecordComments";
import type { WorkflowScope } from "./api";
import { CallLink } from "./CallParts";
import { useWorkflowCode } from "./useWorkflowCode";
import { WORKFLOW_HELP } from "./help";
import { EVENT_TRIGGER_LABEL, FLOW_ROLE_LABEL, stepKindLabel, type Step } from "./types";

/** The comments of a step, as rows inside the panel. */
function StepComments({ projectId, stepId }: { projectId: string; stepId: string }) {
  const { user } = useAuth();
  const comments = useRecordComments(projectId, "workflow_step", stepId);
  return (
    <HeadedSection title="Comments">
      {comments.error && <p role="alert" style={{ color: "var(--color-danger)" }}>{comments.error}</p>}
      <ArtefactCommentsSection<RecordComment>
        bare
        comments={(comments.thread?.comments ?? []).filter((c) => c.pin_id === null)}
        currentUserId={user?.id}
        onPost={async (body) => (await comments.post({ body })) ?? undefined}
        onEdit={async (commentId, body) => { await comments.edit(commentId, body); }}
        onDelete={async (commentId) => { await comments.remove(commentId); }}
        onToggleReaction={async (commentId, reacted) => { await comments.react(commentId, reacted); }}
        onUploadAttachment={async (commentId, file) => { await comments.attach(commentId, file); }}
        onRemoveAttachment={async (commentId, fileId) => { await comments.removeFile(commentId, fileId); }}
      />
    </HeadedSection>
  );
}

/** The tags, links and comments of a stored step. */
export function StepRecordParts({ step, projectId }: { step: Step; projectId: string }) {
  return (
    <div className="stack">
      <RecordTags projectId={projectId} artefactType="workflow_step" artefactId={step.id} />
      <ArtefactLinksPanel compact projectId={projectId} artefactType="workflow_step" artefactId={step.id} />
      <StepComments projectId={projectId} stepId={step.id} />
    </div>
  );
}

/**
 * @param step The step shown.
 * @param projectId The project the page is in; omit on the organisation's pages.
 * @param connections The step's connections, shown under its description when the fields are text; omit to show none.
 * @param editing The step's editable fields; omit to show them as text.
 * @param onClose Closes the panel.
 */
export function StepPanel({
  step, projectId, connections, editing, onClose,
}: { step: Step; projectId?: string; connections?: ReactNode; editing?: ReactNode; onClose: () => void }) {
  const code = useWorkflowCode(step.organization_id);
  const scope: WorkflowScope = projectId
    ? { kind: "project", projectId }
    : { kind: "org", organizationId: step.organization_id ?? "" };
  return (
    <SidePanel title={`Step ${code(step.unique_code)}`} onClose={onClose} resizable="workflow-step">
      {editing ?? (
        <div className="stack">
          <h3 style={{ margin: 0, overflowWrap: "anywhere" }}>{step.name}</h3>
          {projectId && <RecordTags projectId={projectId} artefactType="workflow_step" artefactId={step.id} />}
          <div className="row" style={{ gap: "2rem", flexWrap: "wrap" }}>
            <RecordFieldGroup label="Type" help={WORKFLOW_HELP.stepType}>{stepKindLabel(step)}</RecordFieldGroup>
            {step.step_type === "event" && (
              <RecordFieldGroup label="Flow role" help={WORKFLOW_HELP.stepFlowRole}>{FLOW_ROLE_LABEL[step.flow_role]}</RecordFieldGroup>
            )}
            {step.step_type === "event" && step.trigger !== "none" && (
              <RecordFieldGroup label="Trigger" help={WORKFLOW_HELP.stepTrigger}>
                <span style={{ overflowWrap: "anywhere" }}>
                  {step.trigger_detail ? `${EVENT_TRIGGER_LABEL[step.trigger]}: ${step.trigger_detail}` : EVENT_TRIGGER_LABEL[step.trigger]}
                </span>
              </RecordFieldGroup>
            )}
            <RecordFieldGroup label="Pool" help={WORKFLOW_HELP.stepPool}>
              <span style={{ overflowWrap: "anywhere" }}>{step.pool_name ?? "No pool"}</span>
            </RecordFieldGroup>
            <RecordFieldGroup label="Lane" help={WORKFLOW_HELP.stepLane}>
              <span style={{ overflowWrap: "anywhere" }}>{step.lane_name ?? "No lane"}</span>
            </RecordFieldGroup>
            <RecordFieldGroup label="Stage" help={WORKFLOW_HELP.stepStage}>
              <span style={{ overflowWrap: "anywhere" }}>{step.stage_name ?? "No stage"}</span>
            </RecordFieldGroup>
            {step.call && (
              <RecordFieldGroup label="Calls" help={WORKFLOW_HELP.call}>
                <CallLink call={step.call} scope={scope} from={step.workflow_id} />
              </RecordFieldGroup>
            )}
          </div>
          {step.description ? <MarkdownView text={step.description} /> : <p className="text-muted" style={{ margin: 0 }}>No description.</p>}
          {connections && <HeadedSection title="Connections" help={WORKFLOW_HELP.connections}>{connections}</HeadedSection>}
          {projectId && <ArtefactLinksPanel compact projectId={projectId} artefactType="workflow_step" artefactId={step.id} />}
          {projectId && <StepComments projectId={projectId} stepId={step.id} />}
        </div>
      )}
    </SidePanel>
  );
}
