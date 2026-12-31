/**
 * Module: modules/workflow_capture/WorkflowTypeRulePanel
 *
 * The "Workflow type" group of Workflow settings on Project Admin and Organisation Admin: whether a workflow needs a
 * type, and from when. A project follows its parent project or the organisation until it sets its own rule; the
 * organisation sets the default and may stop projects choosing. A change saves at once and confirms with a toast; the
 * server enforces who may change it. The layout is `WorkflowTierSettings`.
 */
import { LabeledSelect } from "../../components/LabeledSelect";
import { labelOptions } from "../../utils/labelOptions";
import { workflowTypeSettingsApi, type WorkflowTypeSettingsApi } from "./api";
import { WORKFLOW_HELP } from "./help";
import { TYPE_RULE_LABEL, type OrgTypeSettings, type TypeRule } from "./types";
import { FIELD_WIDTH, OrgTierSetting, ProjectTierSetting } from "./WorkflowTierSettings";

const LABEL = "Type of a workflow";

/**
 * @param projectId The project whose rule this edits.
 * @param client The calls (the live ones by default); injectable for stories.
 */
export function ProjectWorkflowTypeRulePanel({
  projectId, client = workflowTypeSettingsApi,
}: { projectId: string; client?: WorkflowTypeSettingsApi }) {
  const read = (settings: Awaited<ReturnType<WorkflowTypeSettingsApi["project"]>>) => ({
    value: settings.type_rule, source: settings.source, locked: settings.locked,
  });
  return (
    <ProjectTierSetting<TypeRule>
      scopeId={projectId}
      text={{
        title: "Workflow type", label: LABEL, help: WORKFLOW_HELP.typeProject, saved: "Type rule saved.",
        loadFailed: "Could not load the workflow type rule.", saveFailed: "Could not save the type rule.",
      }}
      options={labelOptions(TYPE_RULE_LABEL)}
      load={async () => read(await client.project(projectId))}
      save={async (value) => read(await client.setProject(projectId, value))}
      lockedNote="The organisation does not let projects change the type rule."
      lockKey="workflow_capture:type_rule"
    />
  );
}

/**
 * @param orgId The organisation whose rule this edits.
 * @param client The calls (the live ones by default); injectable for stories.
 */
export function OrgWorkflowTypeRulePanel({
  orgId, client = workflowTypeSettingsApi,
}: { orgId: string; client?: WorkflowTypeSettingsApi }) {
  return (
    <OrgTierSetting<OrgTypeSettings>
      scopeId={orgId}
      text={{
        title: "Workflow type", saved: "Type rule saved.", loadFailed: "Could not load the workflow type rule.",
        saveFailed: "Could not save the type rule.",
      }}
      load={() => client.organization(orgId)}
      save={(next) => client.setOrganization(orgId, next)}
      control={(settings, change) => (
        <LabeledSelect
          fixedWidth={FIELD_WIDTH} help={WORKFLOW_HELP.typeOrg} label={LABEL} value={settings.type_rule} placeholder={null}
          options={labelOptions(TYPE_RULE_LABEL)} onChange={(value) => change({ ...settings, type_rule: value as TypeRule })}
        />
      )}
      lock={{ label: "Projects cannot change the type rule", help: WORKFLOW_HELP.typeLock }}
    />
  );
}
