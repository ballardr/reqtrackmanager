/**
 * Module: modules/workflow_capture/WorkflowStepTypePanel
 *
 * The "Common step types" group of Workflow Settings on Project Admin and Organisation Admin: which step types the type
 * chooser lists first; every other type is one level down under More types. A project follows its parent project or the
 * organisation until it sets its own list; the organisation sets the default and may stop projects choosing. A change saves
 * at once and confirms with a toast; the server enforces who may change it. The layout is `WorkflowTierSettings`.
 *
 * Design decisions:
 * - One checkbox per type, in the groups the chooser uses, so the list is chosen against the same structure it appears in.
 * - At least one type stays chosen: the last checkbox is unavailable, because a chooser with nothing first would list only
 *   its second level.
 * - Returning to the inherited list is the pill's button (`Use inherited value`), as for the other settings.
 */
import { CheckboxField } from "../../components/FormFields";
import { RecordFieldGroup } from "../../components/RecordDetailParts";
import { workflowStepTypeSettingsApi, type WorkflowStepTypeSettingsApi } from "./api";
import { BPMN_TYPE_GROUPS } from "./bpmnNotation";
import { WORKFLOW_HELP } from "./help";
import { STEP_TYPE_LABEL, type OrgStepTypeSettings, type StepType } from "./types";
import { OrgTierSetting, ProjectTierControlSetting } from "./WorkflowTierSettings";

const TITLE = "Common step types";
const TEXT = { title: TITLE, saved: "Common step types saved.", loadFailed: "Could not load the common step types.", saveFailed: "Could not save the common step types." };

/** The chosen types after one is turned on or off, in no particular order (the server keeps the canonical one). */
const toggled = (chosen: readonly StepType[], type: StepType, on: boolean): StepType[] =>
  on ? [...chosen, type] : chosen.filter((t) => t !== type);

/**
 * @param value The chosen types.
 * @param onChange Called with the new list.
 * @param disabled Makes every checkbox unavailable.
 * @param help The group's `(?)` text.
 */
function StepTypeChecklist({
  value, onChange, disabled = false, help,
}: { value: readonly StepType[]; onChange: (next: StepType[]) => void; disabled?: boolean; help: string }) {
  return (
    <RecordFieldGroup label={TITLE} help={help}>
      <div className="stack" role="group" aria-label={TITLE}>
        {BPMN_TYPE_GROUPS.map(({ group, types }) => (
          <div key={group} className="row" role="group" aria-label={group} style={{ gap: "var(--space-2) var(--space-5)", flexWrap: "wrap" }}>
            <span className="text-muted" style={{ minWidth: "8rem" }}>{group}</span>
            {types.map((type) => {
              const on = value.includes(type);
              const last = on && value.length <= 1;
              return (
                <CheckboxField
                  key={type} label={STEP_TYPE_LABEL[type]} checked={on} disabled={disabled || last}
                  title={last ? "At least one type stays in the common list." : undefined} helpNotNeeded
                  ariaLabel={`${STEP_TYPE_LABEL[type]} is a common type`} onChange={(checked) => onChange(toggled(value, type, checked))}
                />
              );
            })}
          </div>
        ))}
      </div>
    </RecordFieldGroup>
  );
}

/**
 * @param projectId The project whose list this edits.
 * @param client The calls (the live ones by default); injectable for stories.
 */
export function ProjectWorkflowStepTypePanel({
  projectId, client = workflowStepTypeSettingsApi,
}: { projectId: string; client?: WorkflowStepTypeSettingsApi }) {
  const read = (settings: Awaited<ReturnType<WorkflowStepTypeSettingsApi["project"]>>) => ({
    value: settings.common_step_types, source: settings.source, locked: settings.locked,
  });
  return (
    <ProjectTierControlSetting<StepType[]>
      scopeId={projectId} text={TEXT}
      load={async () => read(await client.project(projectId))}
      save={async (value) => read(await client.setProject(projectId, value))}
      control={(value, change, locked) => (
        <StepTypeChecklist value={value} onChange={change} disabled={locked} help={WORKFLOW_HELP.commonStepTypesProject} />
      )}
      lockedNote="The organisation does not let projects change the common step types."
    />
  );
}

/**
 * @param orgId The organisation whose list this edits.
 * @param client The calls (the live ones by default); injectable for stories.
 */
export function OrgWorkflowStepTypePanel({
  orgId, client = workflowStepTypeSettingsApi,
}: { orgId: string; client?: WorkflowStepTypeSettingsApi }) {
  return (
    <OrgTierSetting<OrgStepTypeSettings>
      scopeId={orgId} text={TEXT}
      load={() => client.organization(orgId)}
      save={(next) => client.setOrganization(orgId, next)}
      control={(settings, change) => (
        <StepTypeChecklist
          value={settings.common_step_types} help={WORKFLOW_HELP.commonStepTypesOrg}
          onChange={(next) => change({ ...settings, common_step_types: next })}
        />
      )}
      lock={{ label: "Projects cannot change the common step types", help: WORKFLOW_HELP.commonStepTypesLock }}
    />
  );
}
