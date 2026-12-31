/**
 * Module: modules/workflow_capture/WorkflowReviewPanel
 *
 * The "Review" group of Workflow settings on Project Admin and Organisation Admin: whether changes made to a workflow
 * during its review are guarded. A project follows its parent project or the organisation until it sets its own value;
 * the organisation sets the default and may stop projects choosing. A change saves at once and confirms with a toast;
 * the server enforces who may change it. The layout is `WorkflowTierSettings`.
 */
import { CheckboxField } from "../../components/FormFields";
import { workflowReviewSettingsApi, type WorkflowReviewSettingsApi } from "./api";
import { WORKFLOW_HELP } from "./help";
import { REVIEW_GUARD_LABEL, type OrgReviewSettings } from "./types";
import { OrgTierSetting, ProjectTierSetting } from "./WorkflowTierSettings";

type Guard = keyof typeof REVIEW_GUARD_LABEL;

const guardOf = (guarded: boolean): Guard => (guarded ? "guarded" : "not_guarded");

/**
 * @param projectId The project whose setting this edits.
 * @param client The calls (the live ones by default); injectable for stories.
 */
export function ProjectWorkflowReviewPanel({
  projectId, client = workflowReviewSettingsApi,
}: { projectId: string; client?: WorkflowReviewSettingsApi }) {
  const read = (settings: Awaited<ReturnType<WorkflowReviewSettingsApi["project"]>>) => ({
    value: guardOf(settings.review_guard),
    source: settings.source,
    locked: settings.locked,
  });
  return (
    <ProjectTierSetting<Guard>
      scopeId={projectId}
      text={{
        title: "Review", label: "Changes during review", help: WORKFLOW_HELP.reviewGuardProject, saved: "Review guard saved.",
        loadFailed: "Could not load the review guard.", saveFailed: "Could not save the review guard.",
      }}
      options={[{ value: "guarded", label: REVIEW_GUARD_LABEL.guarded }, { value: "not_guarded", label: REVIEW_GUARD_LABEL.not_guarded }]}
      load={async () => read(await client.project(projectId))}
      save={async (value) => read(await client.setProject(projectId, value === null ? null : value === "guarded"))}
      lockedNote="The organisation does not let projects change the review guard."
      lockKey="workflow_capture:review_guard"
    />
  );
}

/**
 * @param orgId The organisation whose default this edits.
 * @param client The calls (the live ones by default); injectable for stories.
 */
export function OrgWorkflowReviewPanel({
  orgId, client = workflowReviewSettingsApi,
}: { orgId: string; client?: WorkflowReviewSettingsApi }) {
  return (
    <OrgTierSetting<OrgReviewSettings>
      scopeId={orgId}
      text={{
        title: "Review", saved: "Review guard saved.", loadFailed: "Could not load the review guard.",
        saveFailed: "Could not save the review guard.",
      }}
      load={() => client.organization(orgId)}
      save={(next) => client.setOrganization(orgId, next)}
      control={(settings, change) => (
        <CheckboxField
          help={WORKFLOW_HELP.reviewGuardOrg} label="Guard changes made during review" checked={settings.review_guard}
          onChange={(checked) => change({ ...settings, review_guard: checked })}
        />
      )}
      lock={{ label: "Projects cannot change the review guard", help: WORKFLOW_HELP.reviewGuardLock }}
    />
  );
}
