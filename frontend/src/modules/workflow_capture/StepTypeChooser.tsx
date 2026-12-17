/**
 * Module: modules/workflow_capture/StepTypeChooser
 *
 * The field that chooses a step's type: a button showing the current type's BPMN symbol and name, opening a list of the
 * project's common types, each with its symbol and what it means, and a More types row that expands the rest by group.
 *
 * Responsibilities:
 * - Offer the common types (`useCommonStepTypes`) first and every other type one level down, so a short list serves most
 *   steps and a rarely used type is still one click further.
 * - Open the second level when the current type is in it, so the choice is visible without searching for it.
 * - Report the chosen type and close.
 *
 * Design decisions:
 * - The same `PickerField` shell and `OptionListbox` rows as the Architecture symbol picker, so a picker looks and behaves
 *   alike across the product.
 * - The type's meaning is on the row, never only in the field's `(?)`, so two types can be compared where they are chosen.
 * - A current type outside the common list is in the second level, which opens with the field so the choice shows.
 */
import { useState } from "react";

import { OptionListbox, type ListOption } from "../../components/OptionListbox";
import { PickerField } from "../../components/PickerField";
import { useCommonStepTypes } from "./commonStepTypes";
import { WORKFLOW_HELP } from "./help";
import { stepTypeTiers, STEP_TYPE_MEANING } from "./stepTypes";
import { StepTypeGlyph } from "./StepTypeGlyph";
import { STEP_TYPE_LABEL, type StepType } from "./types";

const option = (type: StepType): ListOption => ({
  key: type, label: STEP_TYPE_LABEL[type], description: STEP_TYPE_MEANING[type], icon: <StepTypeGlyph type={type} />,
});

/**
 * @param value The chosen type.
 * @param onChange Called with the type chosen.
 * @param disabled Makes the field unavailable.
 */
export function StepTypeChooser({
  value, onChange, disabled = false,
}: {
  value: StepType;
  onChange: (type: StepType) => void;
  disabled?: boolean;
}) {
  const common = useCommonStepTypes();
  const [open, setOpen] = useState(false);
  const [expanded, setExpanded] = useState(false);
  const tiers = stepTypeTiers(common);
  const inMore = tiers.more.some((group) => group.types.includes(value));

  return (
    <PickerField
      label="Type" help={WORKFLOW_HELP.stepType} choice={STEP_TYPE_LABEL[value]} picture={<StepTypeGlyph type={value} />}
      open={open} disabled={disabled} panelTitle="Choose the step type"
      onOpenChange={(next) => { if (next) setExpanded(inMore); setOpen(next); }}
    >
      <OptionListbox
        ariaLabel="Step types" value={value}
        groups={[{ options: tiers.common.map(option) }]}
        more={tiers.more.length === 0 ? undefined : {
          label: "More types", expanded, onToggle: () => setExpanded((now) => !now),
          groups: tiers.more.map(({ group, types }) => ({ heading: group, options: types.map(option) })),
        }}
        onChoose={(key) => { onChange(key as StepType); setOpen(false); }}
      />
    </PickerField>
  );
}
