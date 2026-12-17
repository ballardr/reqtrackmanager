/**
 * Module: modules/workflow_capture/WorkflowSettingFields
 *
 * The workflow settings fields, drawn once for the create and edit dialog (`WorkflowFields`) and for the Configuration tab
 * (`WorkflowSettingsPanel`): the choice lists (lane labels, line names, connection routing, boundary event symbol and
 * position) and the default failure mode with the step that handles it.
 *
 * Responsibilities:
 * - Own the label, help and options of each setting, so a setting exists in one place.
 *
 * Design decisions:
 * - The groups are controlled and store nothing: the dialog keeps its values until Save, and the tab stores a choice as it
 *   is made and the failure text through its own Save and Cancel.
 * - Each group renders grid children (fragment), so the caller's `FormGrid` places them.
 *
 * Dependencies: shared form fields, `WORKFLOW_HELP`, the module's label maps.
 */
import { TextAreaField } from "../../components/FormFields";
import { FormGridFull } from "../../components/FormGrid";
import { LabeledSelect } from "../../components/LabeledSelect";
import { labelOptions } from "../../utils/labelOptions";
import { WORKFLOW_HELP } from "./help";
import {
  BOUNDARY_POSITION_LABEL, BOUNDARY_SYMBOL_LABEL, CONNECTION_ROUTING_LABEL, LANE_LABEL_LABEL, LINE_NAMES_LABEL, TEXT_MAX,
  type BoundaryPosition, type BoundarySymbol, type ConnectionRouting, type FailureSettings, type LaneLabel, type LineNames,
  type SettingChoices,
} from "./types";

/**
 * The five choice lists.
 *
 * @param values The current choices.
 * @param onChange Called with the setting changed and its new value.
 * @param disabled Makes every list unavailable (a viewer, or a save in progress).
 */
export function WorkflowSettingChoices({
  values, onChange, disabled = false,
}: {
  values: SettingChoices;
  onChange: <K extends keyof SettingChoices>(key: K, value: SettingChoices[K]) => void;
  disabled?: boolean;
}) {
  return (
    <>
      <LabeledSelect
        label="Lane labels" help={WORKFLOW_HELP.laneLabel} placeholder={null} value={values.lane_label} disabled={disabled}
        onChange={(value) => onChange("lane_label", value as LaneLabel)} options={labelOptions(LANE_LABEL_LABEL)}
      />
      <LabeledSelect
        label="Line names" help={WORKFLOW_HELP.lineNames} placeholder={null} value={values.line_names} disabled={disabled}
        onChange={(value) => onChange("line_names", value as LineNames)} options={labelOptions(LINE_NAMES_LABEL)}
      />
      <LabeledSelect
        label="Connection routing" help={WORKFLOW_HELP.connectionRouting} placeholder={null} value={values.connection_routing}
        disabled={disabled} onChange={(value) => onChange("connection_routing", value as ConnectionRouting)}
        options={labelOptions(CONNECTION_ROUTING_LABEL)}
      />
      <LabeledSelect
        label="Boundary event symbol" help={WORKFLOW_HELP.boundarySymbol} placeholder={null} value={values.boundary_symbol}
        disabled={disabled} onChange={(value) => onChange("boundary_symbol", value as BoundarySymbol)}
        options={labelOptions(BOUNDARY_SYMBOL_LABEL)}
      />
      <LabeledSelect
        label="Boundary event position" help={WORKFLOW_HELP.boundaryPosition} placeholder={null} value={values.boundary_position}
        disabled={disabled} onChange={(value) => onChange("boundary_position", value as BoundaryPosition)}
        options={labelOptions(BOUNDARY_POSITION_LABEL)}
      />
    </>
  );
}

/**
 * The default failure mode and, once it is described, the step that handles it.
 *
 * @param values The current text and step.
 * @param onChange Called with the changed pair.
 * @param handlers The steps that may handle the failure; omit when creating, since a new workflow has none.
 * @param disabled Makes both fields unavailable.
 */
export function WorkflowFailureFields({
  values, onChange, handlers, disabled = false,
}: {
  values: FailureSettings;
  onChange: (values: FailureSettings) => void;
  handlers?: { value: string; label: string }[];
  disabled?: boolean;
}) {
  const described = values.default_failure_description.trim() !== "";
  return (
    <>
      <FormGridFull>
        <TextAreaField
          markdown label="Default failure mode" help={WORKFLOW_HELP.defaultFailure} value={values.default_failure_description}
          disabled={disabled} onChange={(text) => onChange({ ...values, default_failure_description: text })}
          inputProps={{ maxLength: TEXT_MAX }}
        />
      </FormGridFull>
      {handlers && (
        <FormGridFull>
          <LabeledSelect
            label="Failure handled by" help={WORKFLOW_HELP.defaultFailureStep} placeholder="No particular step"
            value={described ? values.default_failure_step_id ?? "" : ""} disabled={disabled || !described || handlers.length === 0}
            onChange={(value) => onChange({ ...values, default_failure_step_id: value || null })} options={handlers}
          />
        </FormGridFull>
      )}
    </>
  );
}
