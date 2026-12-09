/**
 * Module: modules/workflow_capture/diagramEditor
 *
 * What the BPMN and service blueprint editors share: who may change a diagram, what a save can come back with, what
 * the saving controls need of an editor, and the name a diagram's browser draft is kept under.
 */
import { ApiError } from "../../api/client";
import { toErrorMessage } from "../../context/ToastContext";
import type { WorkflowScope } from "./api";
import { stepsInUse } from "./stepsInUse";
import type { Capabilities, DiagramKind, RevisionView, WorkflowDetail } from "./types";

export const NO_RIGHTS: Capabilities = {
  manage_workflows: false, manage_steps: false, approve_workflows: false, approval_required: false,
  publish_workflows: false,
};

export type SaveOutcome =
  | { kind: "saved" }
  /** Steps with links or comments are no longer drawn; save again saying what happens to them. */
  | { kind: "choose"; steps: string[] }
  | { kind: "conflict" }
  | { kind: "failed"; message: string };

export interface DiagramEditor<M> {
  model: M | null;
  /** The model as comparable text: what a save would send. */
  signature: string;
  dirty: boolean;
  saving: boolean;
  /** A browser draft was restored that is behind the stored diagram, so it cannot be saved over it. */
  stale: boolean;
  /** The stored version the edits were made against. */
  baseVersion: number;
  /** Names the diagram's browser draft; `null` while loading or when the viewer cannot change it. */
  draftKey: string | null;
  save(linkedSteps?: "keep" | "delete"): Promise<SaveOutcome>;
  /** Puts the stored content back, as a change that can be undone. */
  discard(): void;
  /** Drops unsaved changes and reads the diagram again. */
  reload(): void;
}

/** The address of a diagram's editor, or `null` for a diagram that is only written. */
export function diagramEditorPath(
  workflowPath: string, diagram: { id: string; kind: DiagramKind }, view?: RevisionView,
): string | null {
  if (diagram.kind === "written") return null;
  const segment = diagram.kind === "bpmn" ? "diagrams" : "blueprints";
  return `${workflowPath}/${segment}/${diagram.id}${view ? `?view=${view}` : ""}`;
}

export const diagramDraftKey = (diagramId: string) => `workflow-diagram.${diagramId}`;

/** Whether the viewer may change the diagram: only through the workflow's own owner, and never the version still served. */
export function mayEditDiagram(
  scope: WorkflowScope, workflow: WorkflowDetail, capabilities: Capabilities,
): boolean {
  const own = scope.kind === "org" || workflow.project_id !== null;
  return own && capabilities.manage_workflows && capabilities.manage_steps && workflow.revision?.showing !== "active";
}

/** The address of the workflow a diagram belongs to. */
export function workflowPathOf(scope: WorkflowScope, workflowId: string): string {
  return scope.kind === "project"
    ? `/projects/${scope.projectId}/modules/workflow_capture/${workflowId}`
    : `/orgs/${scope.organizationId}/modules/workflow_capture/workflows/${workflowId}`;
}

/** The address of a workflow of any owner: another project's own page, else the workflow within the current scope. */
export function ownedWorkflowPath(scope: WorkflowScope, projectId: string | null, workflowId: string): string {
  return projectId ? `/projects/${projectId}/modules/workflow_capture/${workflowId}` : workflowPathOf(scope, workflowId);
}

export const revisionViewOf = (requested: string | null): RevisionView | undefined =>
  requested === "draft" || requested === "active" ? requested : undefined;

/** What a refused save means. */
export function saveRefusal(error: unknown): SaveOutcome {
  const steps = stepsInUse(error);
  if (steps) return { kind: "choose", steps };
  if (error instanceof ApiError && error.status === 409) return { kind: "conflict" };
  return { kind: "failed", message: toErrorMessage(error, "The diagram could not be saved.") };
}
