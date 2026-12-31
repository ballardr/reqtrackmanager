/**
 * Module: modules/workflow_capture/WorkflowContentPanel
 *
 * The "Approval" group of Workflow settings on Project Admin and Organisation Admin: what content a workflow needs
 * before it may be submitted or approved. A project follows its parent project or the organisation until it sets its
 * own rule; the organisation sets the default and may stop projects choosing. A change saves at once and confirms with a
 * toast; the server enforces who may change it. The layout is `WorkflowTierSettings`.
 */
import { LabeledSelect } from "../../components/LabeledSelect";
import { labelOptions } from "../../utils/labelOptions";
import { workflowContentSettingsApi, type WorkflowContentSettingsApi } from "./api";
import { WORKFLOW_HELP } from "./help";
import { CONTENT_RULE_LABEL, type ContentRule, type OrgContentSettings } from "./types";
import { FIELD_WIDTH, OrgTierSetting, ProjectTierSetting } from "./WorkflowTierSettings";

/**
 * @param projectId The project whose rule this edits.
 * @param client The calls (the live ones by default); injectable for stories.
 */
export function ProjectWorkflowContentPanel({
  projectId, client = workflowContentSettingsApi,
}: { projectId: string; client?: WorkflowContentSettingsApi }) {
  const read = (settings: Awaited<ReturnType<WorkflowContentSettingsApi["project"]>>) => ({
    value: settings.content_rule, source: settings.source, locked: settings.locked,
  });
  return (
    <ProjectTierSetting<ContentRule>
      scopeId={projectId}
      text={{
        title: "Approval", label: "Content needed to approve", help: WORKFLOW_HELP.contentProject, saved: "Content rule saved.",
        loadFailed: "Could not load the workflow content rule.", saveFailed: "Could not save the content rule.",
      }}
      options={labelOptions(CONTENT_RULE_LABEL)}
      load={async () => read(await client.project(projectId))}
      save={async (value) => read(await client.setProject(projectId, value))}
      lockedNote="The organisation does not let projects change the content rule."
      lockKey="workflow_capture:content_rule"
    />
  );
}

/**
 * @param orgId The organisation whose rule this edits.
 * @param client The calls (the live ones by default); injectable for stories.
 */
export function OrgWorkflowContentPanel({
  orgId, client = workflowContentSettingsApi,
}: { orgId: string; client?: WorkflowContentSettingsApi }) {
  return (
    <OrgTierSetting<OrgContentSettings>
      scopeId={orgId}
      text={{
        title: "Approval", saved: "Content rule saved.", loadFailed: "Could not load the workflow content rule.",
        saveFailed: "Could not save the content rule.",
      }}
      load={() => client.organization(orgId)}
      save={(next) => client.setOrganization(orgId, next)}
      control={(settings, change) => (
        <LabeledSelect
          fixedWidth={FIELD_WIDTH} help={WORKFLOW_HELP.contentOrg} label="Content needed to approve" value={settings.content_rule} placeholder={null}
          options={labelOptions(CONTENT_RULE_LABEL)} onChange={(value) => change({ ...settings, content_rule: value as ContentRule })}
        />
      )}
      lock={{ label: "Projects cannot change the content rule", help: WORKFLOW_HELP.contentLock }}
    />
  );
}
