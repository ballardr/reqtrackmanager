/**
 * Module: modules/decisions/comparisons/CellValueField
 *
 * The field for the value of one option under one criterion, by the criterion's type: a score, a result, a text or a number. The
 * dialog of a cell and the one of an agreed value draw the same field.
 *
 * External dependencies: the shared form fields, `matrixModel`.
 */
import { TextAreaField, TextField } from "../../../components/FormFields";
import { LabeledSelect } from "../../../components/LabeledSelect";
import { labelOptions } from "../../../utils/labelOptions";
import { COMPARISONS_HELP } from "./help";
import { valueProblem } from "./matrixModel";
import { ASSESSMENT_RESULT_LABEL } from "./partTypes";
import { VALUE_NAME } from "./types";
import type { CriterionType } from "./types";

const VALUE_WIDTH = "14rem";

/**
 * @param type / unit The criterion's type and, for a Number, its unit.
 * @param scale The lowest and highest score of the criterion.
 * @param value The value as text.
 * @param onChange Receives the new text.
 * @param agreed Whether it is the value a panel agrees, which has to be given.
 */
export function CellValueField({ type, unit, scale, value, onChange, agreed = false }: {
  type: CriterionType;
  unit: string | null;
  scale: { min: number; max: number };
  value: string;
  onChange: (value: string) => void;
  agreed?: boolean;
}) {
  const name = agreed ? `Agreed ${VALUE_NAME[type].toLowerCase()}` : VALUE_NAME[type];
  const help = agreed ? COMPARISONS_HELP.agreedScore : COMPARISONS_HELP.value[type];
  if (type === "text") return <TextAreaField markdown="math" required={agreed} help={help} label={name} value={value} onChange={onChange} />;
  if (type === "pass_fail") {
    return (
      <LabeledSelect
        required={agreed} fixedWidth={VALUE_WIDTH} help={help} label={name} placeholder="–" value={value} onChange={onChange}
        options={labelOptions(ASSESSMENT_RESULT_LABEL)}
      />
    );
  }
  const note = type === "scale" ? ` (from ${scale.min} to ${scale.max})` : unit ? ` (${unit})` : "";
  return (
    <div style={{ maxWidth: VALUE_WIDTH }}>
      <TextField
        required={agreed} help={help} label={`${name}${note}`} value={value} onChange={onChange} hint={valueProblem(type, value, scale) ?? undefined}
        inputProps={{ type: "number", step: "any", ...(type === "scale" && { min: scale.min, max: scale.max }) }}
      />
    </div>
  );
}
