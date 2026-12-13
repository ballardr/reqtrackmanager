/**
 * Module: modules/workflow_capture/contentEditor
 *
 * What the BPMN and Blueprint views share: who may change a workflow's content, what a save can come back with, what the
 * saving controls need of an editor, and the addresses of a workflow.
 */
import { ApiError } from "../../api/client";
import { toErrorMessage } from "../../context/ToastContext";
import type { WorkflowScope } from "./api";
import { stepsInUse } from "./stepsInUse";
import type { Capabilities, RevisionView, WorkflowDetail } from "./types";

export const NO_RIGHTS: Capabilities = {
  manage_workflows: false, manage_steps: false, approve_workflows: false, publish_workflows: false,
};

export type SaveOutcome =
  | { kind: "saved" }
  /** Steps with links or comments are no longer in the content; save again saying what happens to them. */
  | { kind: "choose"; steps: string[] }
  | { kind: "conflict" }
  | { kind: "failed"; message: string };

/** What `useContentSaving` needs of an editor. */
export interface ContentEditor<M> {
  model: M | null;
  /** The model as comparable text: what a save would send. */
  signature: string;
  dirty: boolean;
  saving: boolean;
  /** A browser draft was restored that is behind the stored content, or the stored content changed under unsaved edits. */
  stale: boolean;
  /** The stored version the edits were made against. */
  baseVersion: number;
  /** Names the workflow's browser draft; `null` while loading or when the viewer cannot change it. */
  draftKey: string | null;
  save(linkedSteps?: "keep" | "delete"): Promise<SaveOutcome>;
  /** Puts the stored content back, as a change that can be undone. */
  discard(): void;
  /** Drops unsaved changes and reads the workflow again. */
  reload(): void;
}

export const workflowDraftKey = (workflowId: string) => `workflow-content.${workflowId}`;

/**
 * Whether the viewer may change the workflow's content in the BPMN and Blueprint views: only through the workflow's own
 * owner, with the right to change workflows and steps, and never on an Approved workflow or the version still served.
 */
export function mayEditContent(scope: WorkflowScope, workflow: WorkflowDetail, capabilities: Capabilities): boolean {
  const own = scope.kind === "org" || workflow.project_id !== null;
  return own && workflow.status !== "approved" && capabilities.manage_workflows && capabilities.manage_steps
    && workflow.revision?.showing !== "approved";
}

/** The address of a workflow within the scope the page is in. */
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
  requested === "draft" || requested === "approved" ? requested : undefined;

/** What a refused save means. */
export function saveRefusal(error: unknown): SaveOutcome {
  const steps = stepsInUse(error);
  if (steps) return { kind: "choose", steps };
  if (error instanceof ApiError && error.status === 409) return { kind: "conflict" };
  return { kind: "failed", message: toErrorMessage(error, "The changes could not be saved.") };
}
