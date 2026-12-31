/**
 * Module: modules/workflow_capture/WorkflowStepTypePanel
 *
 * The "Common step types" group of Workflow settings on Project Admin and Organisation Admin: which step types the type
 * chooser lists first; every other type is one level down under More types. A project follows its parent project or the
 * organisation until it sets its own list; the organisation sets the default and may stop projects choosing. A change saves
 * at once and confirms with a toast; the server enforces who may change it. The card is `WorkflowTierSettings`.
 *
 * Design decisions:
 * - One table, a row per type (its symbol, name and meaning, as the chooser shows them) under a heading row per category the
 *   chooser groups by, so the list is chosen against the structure it appears in and the meaning is beside the name.
 * - The Common column is a checkbox in each row, named for its row, as the Areas table's Line above is.
 * - At least one type stays chosen: the last checkbox is unavailable, because a chooser with nothing first would list only
 *   its second level.
 * - Returning to the inherited list is the pill's button (`Use inherited value`), as for the other settings.
 */
import { CellText } from "../../components/CellText";
import { DirectoryTable, type DirectoryColumn } from "../../components/DirectoryTable";
import { InlineCheckbox } from "../../components/FormFields";
import { Tooltip } from "../../components/Tooltip";
import { workflowStepTypeSettingsApi, type WorkflowStepTypeSettingsApi } from "./api";
import { BPMN_TYPE_GROUPS } from "./bpmnNotation";
import { WORKFLOW_HELP } from "./help";
import { STEP_TYPE_MEANING } from "./stepTypes";
import { StepTypeGlyph } from "./StepTypeGlyph";
import { STEP_TYPE_LABEL, type OrgStepTypeSettings, type StepType } from "./types";
import { OrgTierSetting, ProjectTierControlSetting } from "./WorkflowTierSettings";

const TITLE = "Common step types";
const TEXT = { title: TITLE, saved: "Common step types saved.", loadFailed: "Could not load the common step types.", saveFailed: "Could not save the common step types." };

/** The widest the table is drawn, so the meaning column does not run across a wide card. */
const TABLE_WIDTH = "56rem";

/** One row of the table: a type and the category it is listed under. */
interface TypeRow {
  type: StepType;
  group: string;
}

const ROWS: readonly TypeRow[] = BPMN_TYPE_GROUPS.flatMap(({ group, types }) => types.map((type) => ({ type, group })));

/** The chosen types after one is turned on or off, in no particular order (the server keeps the canonical one). */
const toggled = (chosen: readonly StepType[], type: StepType, on: boolean): StepType[] =>
  on ? [...chosen, type] : chosen.filter((t) => t !== type);

/**
 * @param value The chosen types.
 * @param onChange Called with the new list.
 * @param disabled Makes every checkbox unavailable.
 * @param help The Common column's `(?)` text.
 */
function StepTypeTable({
  value, onChange, disabled = false, help,
}: { value: readonly StepType[]; onChange: (next: StepType[]) => void; disabled?: boolean; help: string }) {
  const columns: DirectoryColumn<TypeRow>[] = [
    { key: "symbol", label: "Symbol", fixedWidth: "5rem", render: ({ type }) => <StepTypeGlyph type={type} /> },
    { key: "type", label: "Type", minWidth: "9rem", render: ({ type }) => <CellText lines={2}>{STEP_TYPE_LABEL[type]}</CellText> },
    { key: "meaning", label: "Meaning", minWidth: "14rem", render: ({ type }) => <CellText lines={2} className="text-muted">{STEP_TYPE_MEANING[type]}</CellText> },
    {
      key: "common", label: "Common", help, fixedWidth: "8rem",
      render: ({ type }) => {
        const on = value.includes(type);
        const last = on && value.length <= 1;
        return (
          <Tooltip label="At least one type stays in the common list." disabled={!last}>
            <span>
              <InlineCheckbox
                ariaLabel={`${STEP_TYPE_LABEL[type]} is a common type`} checked={on} disabled={disabled || last}
                onChange={(checked) => onChange(toggled(value, type, checked))}
              />
            </span>
          </Tooltip>
        );
      },
    },
  ];
  return (
    <div style={{ maxWidth: TABLE_WIDTH }}>
      {/* filter-not-needed: a fixed set of step types */}
      <DirectoryTable ariaLabel={TITLE} columns={columns} rows={ROWS as TypeRow[]} rowKey={(row) => row.type} groupHeading={(row) => row.group} emptyState={null} />
    </div>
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
        <StepTypeTable value={value} onChange={change} disabled={locked} help={WORKFLOW_HELP.commonStepTypesProject} />
      )}
      lockedNote="The organisation does not let projects change the common step types."
      lockKey="workflow_capture:common_step_types"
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
        <StepTypeTable
          value={settings.common_step_types} help={WORKFLOW_HELP.commonStepTypesOrg}
          onChange={(next) => change({ ...settings, common_step_types: next })}
        />
      )}
      lock={{ label: "Projects cannot change the common step types", help: WORKFLOW_HELP.commonStepTypesLock }}
    />
  );
}
