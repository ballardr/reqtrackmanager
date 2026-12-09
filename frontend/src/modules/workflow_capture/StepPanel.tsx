/**
 * Module: modules/workflow_capture/StepPanel
 *
 * One step beside its workflow's page: its type, lane, stage, the diagram it calls and its description, and in a project
 * its tags, places, links and comments. A step has no page of its own, so this is where its address leads.
 *
 * Design decisions:
 * - The panel does not edit the step's fields itself; Edit opens the step's own form.
 * - An organisation's page shows no tags, links or comments: they belong to a project.
 *
 * External dependencies: `SidePanel`, `RecordTags`, `ArtefactLinksPanel`, `ArtefactCommentsSection`.
 */
import { ArtefactCommentsSection } from "../../components/ArtefactCommentsSection";
import { ArtefactLinksPanel } from "../../components/ArtefactLinksPanel";
import { HeadedSection } from "../../components/HeadedSection";
import { ItemRow } from "../../components/ItemRow";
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
import { STEP_TYPE_LABEL, type Step } from "./types";

/** The comments of a step, as rows inside the panel. */
function StepComments({ projectId, stepId }: { projectId: string; stepId: string }) {
  const { user } = useAuth();
  const comments = useRecordComments(projectId, "workflow_step", stepId);
  return (
    <HeadedSection title="Comments">
      {comments.error && <p role="alert" style={{ color: "var(--color-danger)" }}>{comments.error}</p>}
      <ArtefactCommentsSection
        bare
        comments={(comments.thread?.comments ?? []).filter((c) => c.pin_id === null)}
        currentUserId={user?.id}
        onPost={async (body) => { await comments.add({ body }); }}
        onEdit={async (commentId, body) => { await comments.edit(commentId, body); }}
      />
    </HeadedSection>
  );
}

/**
 * @param step The step shown.
 * @param projectId The project the page is in; omit on the organisation's pages.
 * @param onEdit Opens the step's form; omit for a viewer who may not change it.
 * @param onClose Closes the panel.
 */
export function StepPanel({
  step, projectId, onEdit, onClose,
}: { step: Step; projectId?: string; onEdit?: () => void; onClose: () => void }) {
  const code = useWorkflowCode(step.organization_id);
  const scope: WorkflowScope = projectId
    ? { kind: "project", projectId }
    : { kind: "org", organizationId: step.organization_id ?? "" };
  return (
    <SidePanel title={`Step ${code(step.unique_code)}`} onClose={onClose} resizable="workflow-step">
      <div className="stack">
        <ItemRow
          align="start"
          actions={onEdit && <button type="button" className="btn btn-sm" onClick={onEdit}>Edit step</button>}
        >
          <h3 style={{ margin: 0, overflowWrap: "anywhere" }}>{step.name}</h3>
        </ItemRow>
        {projectId && <RecordTags projectId={projectId} artefactType="workflow_step" artefactId={step.id} />}
        <div className="row" style={{ gap: "2rem", flexWrap: "wrap" }}>
          <RecordFieldGroup label="Type" help={WORKFLOW_HELP.stepType}>{STEP_TYPE_LABEL[step.step_type]}</RecordFieldGroup>
          <RecordFieldGroup label="Lane" help={WORKFLOW_HELP.stepLane}>
            <span style={{ overflowWrap: "anywhere" }}>{step.lane_name ?? "No lane"}</span>
          </RecordFieldGroup>
          {step.step_type === "blueprint_step" && (
            <RecordFieldGroup label="Stage" help={WORKFLOW_HELP.blueprintStepStage}>
              <span style={{ overflowWrap: "anywhere" }}>{step.stage_name ?? "No stage"}</span>
            </RecordFieldGroup>
          )}
          {step.call && (
            <RecordFieldGroup label="Calls" help={WORKFLOW_HELP.call}>
              <CallLink call={step.call} scope={scope} from={step.workflow_id} />
            </RecordFieldGroup>
          )}
        </div>
        {step.description ? <MarkdownView text={step.description} /> : <p className="text-muted" style={{ margin: 0 }}>No description.</p>}
        {projectId && <ArtefactLinksPanel compact projectId={projectId} artefactType="workflow_step" artefactId={step.id} />}
        {projectId && <StepComments projectId={projectId} stepId={step.id} />}
      </div>
    </SidePanel>
  );
}
