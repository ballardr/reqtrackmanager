/**
 * Module: modules/decisions/comparisons/CriterionSettingsFields
 *
 * The fields for the type of an evaluation criterion and the settings its type offers: how options are scored, whether the criterion
 * is mandatory and from which score, whether it adds to the total, its unit and who gives its value. The criterion form and the
 * template of a comparison type draw the same fields.
 *
 * External dependencies: the shared form fields, `criterionSettings`.
 */
import { CheckboxField, TextField } from "../../../components/FormFields";
import { LabeledSelect } from "../../../components/LabeledSelect";
import { labelOptions } from "../../../utils/labelOptions";
import { isJudged, minimumProblem, usualSettings } from "./criterionSettings";
import type { CriterionSettings } from "./criterionSettings";
import { withLock, type FieldLock } from "./enforcedText";
import { COMPARISONS_HELP } from "./help";
import { CRITERION_TYPE_LABEL, SCORE_METHOD_LABEL } from "./types";
import type { CriterionType, ScoreMethod } from "./types";

const SELECT_WIDTH = "14rem";

/** What the help of the weight says for each type that can have one. */
const weightHelp = (type: CriterionType) => (type === "pass_fail" ? COMPARISONS_HELP.passFailWeighted : COMPARISONS_HELP.scaleWeighted);

/**
 * @param value The settings; null while the server chooses them from the source records.
 * @param onChange Receives the settings that changed.
 * @param scale The lowest and highest score.
 * @param isIndependent Whether evaluators score separately, which is when it matters who gives a text or number.
 * @param isNew Whether a chosen type brings its usual settings; a stored criterion keeps its own.
 * @param lock Why the type, the mandatory setting and the minimum score cannot be changed; left out where they can.
 * @param fromSource The words for the choice that leaves the type to the source records; left out where there is none.
 */
export function CriterionSettingsFields({ value, onChange, scale, isIndependent, isNew, lock, fromSource }: {
  value: CriterionSettings | null;
  onChange: (changed: CriterionSettings | null) => void;
  scale: { min: number; max: number };
  isIndependent: boolean;
  isNew: boolean;
  lock?: FieldLock;
  fromSource?: string;
}) {
  const change = (values: Partial<CriterionSettings>) => value && onChange({ ...value, ...values });
  const choose = (next: string) => {
    if (next === "") onChange(null);
    else if (isNew || !value) onChange(usualSettings(next as CriterionType));
    else change({ criterion_type: next as CriterionType });
  };
  const type = value?.criterion_type;
  const held = { disabled: lock !== undefined, hint: lock?.hint };
  return (
    <>
      <LabeledSelect
        fixedWidth={SELECT_WIDTH} placeholder={fromSource ?? null} help={withLock(COMPARISONS_HELP.criterionType, lock)} label="Type" value={type ?? ""}
        onChange={choose} options={labelOptions(CRITERION_TYPE_LABEL)} {...held}
      />
      {value && type === "scale" && (
        <LabeledSelect
          fixedWidth={SELECT_WIDTH} placeholder={null} help={COMPARISONS_HELP.scoreMethod} label="How options are scored" value={value.score_method}
          onChange={(next) => change({ score_method: next as ScoreMethod })} options={labelOptions(SCORE_METHOD_LABEL)}
        />
      )}
      {value && type === "number" && (
        <TextField
          help={COMPARISONS_HELP.unit} label="Unit" value={value.unit ?? ""} onChange={(unit) => change({ unit: unit || null })}
          inputProps={{ maxLength: 40 }}
        />
      )}
      {value && type && isJudged(type) && (
        <CheckboxField
          heading="Weight" label="Adds to the total" help={weightHelp(type)} checked={value.is_weighted}
          onChange={(is_weighted) => change({ is_weighted })}
        />
      )}
      {value && type && (
        <CheckboxField
          heading="Mandatory" label="Every option has to meet it" help={withLock(COMPARISONS_HELP.mandatory[type], lock)} checked={value.is_mandatory}
          onChange={(is_mandatory) => change({ is_mandatory })} {...held}
        />
      )}
      {value && type === "scale" && value.is_mandatory && (
        <TextField
          required label={`Minimum score (from ${scale.min} to ${scale.max})`} value={value.minimum_score ?? ""}
          help={withLock(
            value.score_method === "pairwise" ? `${COMPARISONS_HELP.minimumScore}\n${COMPARISONS_HELP.minimumInPairs}` : COMPARISONS_HELP.minimumScore, lock,
          )}
          onChange={(minimum) => change({ minimum_score: minimum || null })} disabled={held.disabled} hint={lock?.hint ?? (minimumProblem(value, scale) || undefined)}
          inputProps={{ type: "number", min: scale.min, max: scale.max, step: "any" }}
        />
      )}
      {value && type && !isJudged(type) && (isIndependent || value.given_by_evaluators) && (
        <CheckboxField
          heading="Given by" label="Each evaluator separately" help={COMPARISONS_HELP.givenByEvaluators} checked={value.given_by_evaluators}
          onChange={(given_by_evaluators) => change({ given_by_evaluators })}
        />
      )}
    </>
  );
}
