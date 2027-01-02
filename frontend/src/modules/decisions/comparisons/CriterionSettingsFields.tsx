/**
 * Module: modules/decisions/comparisons/CriterionSettingsFields
 *
 * The fields for the type of an evaluation criterion and the settings its type offers: how options are scored and on which scale,
 * whether the criterion is mandatory and from which score, whether it adds to the total and how, its unit and who gives its value. The criterion form and the
 * template of a comparison type draw the same fields.
 *
 * External dependencies: the shared form fields, `criterionSettings`.
 */
import { CheckboxField, TextField } from "../../../components/FormFields";
import { LabeledSelect } from "../../../components/LabeledSelect";
import { labelOptions } from "../../../utils/labelOptions";
import {
  givesScore, isJudged, isScale, MAX_SCALE, minimumProblem, numberScoringProblem, resultScoresProblem, SCALE_HINT, scaleIn, settingsOf, usualSettings,
} from "./criterionSettings";
import type { CriterionForm } from "./criterionSettings";
import { withLock, type FieldLock } from "./enforcedText";
import { COMPARISONS_HELP } from "./help";
import { NumberScoringFields } from "./NumberScoringFields";
import { CRITERION_TYPE_LABEL, SCORE_METHOD_LABEL } from "./types";
import type { CriterionType, ScoreMethod } from "./types";

const SELECT_WIDTH = "14rem";

/** What the help of the weight says for each type that can have one. */
const WEIGHT_HELP: Record<Exclude<CriterionType, "text">, string> = {
  scale: COMPARISONS_HELP.scaleWeighted, pass_fail: COMPARISONS_HELP.passFailWeighted, number: COMPARISONS_HELP.numberWeighted,
};

/**
 * @param value The settings; null while the server chooses them from the source records.
 * @param onChange Receives the settings that changed.
 * @param scale The lowest and highest score of a criterion without a scale of its own.
 * @param isIndependent Whether evaluators score separately, which is when it matters who gives a text or number.
 * @param isNew Whether a chosen type brings its usual settings; a stored criterion keeps its own.
 * @param lock Why the type, the mandatory setting, and the minimum score and scale of a Scale cannot be changed; left out where they can.
 * @param fromSource The words for the choice that leaves the type to the source records; left out where there is none.
 */
export function CriterionSettingsFields({ value, onChange, scale, isIndependent, isNew, lock, fromSource }: {
  value: CriterionForm | null;
  onChange: (changed: CriterionForm | null) => void;
  scale: { min: number; max: number };
  isIndependent: boolean;
  isNew: boolean;
  lock?: FieldLock;
  fromSource?: string;
}) {
  const change = (values: Partial<CriterionForm>) => value && onChange({ ...value, ...values });
  const choose = (next: string) => {
    if (next === "") onChange(null);
    else if (isNew || !value) onChange(settingsOf(usualSettings(next as CriterionType)));
    else change({ criterion_type: next as CriterionType });
  };
  const type = value?.criterion_type;
  const own = value?.own_scale ?? null;
  // While its ends are being typed, the fields below name the comparison's scale.
  const used = (value && scaleIn(value, scale)) ?? scale;
  const scaleLock = type === "scale" ? lock : undefined;
  const setScale = (ends: Partial<NonNullable<CriterionForm["own_scale"]>>) => own && change({ own_scale: { ...own, ...ends } });
  const scoreProps = { type: "number", min: used.min, max: used.max, step: "any" } as const;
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
      {value && type && type !== "text" && (
        <CheckboxField
          heading="Weight" label="Adds to the total" help={WEIGHT_HELP[type]} checked={value.is_weighted}
          onChange={(is_weighted) => change({ is_weighted })}
        />
      )}
      {value && givesScore(value) && (
        <CheckboxField
          heading="Scale" label="Has a scale of its own" help={withLock(COMPARISONS_HELP.ownScale, scaleLock)} checked={own !== null}
          onChange={(has) => change({ own_scale: has ? { min: String(scale.min), max: String(scale.max) } : null })}
          disabled={scaleLock !== undefined} hint={scaleLock?.hint ?? (own ? undefined : `Uses the scale of the comparison, ${scale.min} to ${scale.max}.`)}
        />
      )}
      {value && givesScore(value) && own && (
        <>
          <TextField
            required help={withLock(COMPARISONS_HELP.ownScaleEnds, scaleLock)} label="Lowest score of the criterion" value={own.min} onChange={(min) => setScale({ min })}
            disabled={scaleLock !== undefined} hint={scaleLock?.hint} inputProps={{ type: "number", min: 0, max: MAX_SCALE, step: 1 }}
          />
          <TextField
            required help={withLock(COMPARISONS_HELP.ownScaleEnds, scaleLock)} label="Highest score of the criterion" value={own.max} onChange={(max) => setScale({ max })}
            disabled={scaleLock !== undefined} hint={scaleLock?.hint ?? (isScale(own.min, own.max) ? undefined : SCALE_HINT)}
            inputProps={{ type: "number", min: 1, max: MAX_SCALE, step: 1 }}
          />
        </>
      )}
      {value && type === "pass_fail" && value.is_weighted && (
        <>
          <TextField
            help={COMPARISONS_HELP.passScore} label="Score of a pass" value={value.pass_score ?? ""} placeholder={String(used.max)}
            onChange={(score) => change({ pass_score: score || null })} inputProps={scoreProps}
          />
          <TextField
            help={COMPARISONS_HELP.failScore} label="Score of a fail" value={value.fail_score ?? ""} placeholder={String(used.min)}
            onChange={(score) => change({ fail_score: score || null })} inputProps={scoreProps} hint={resultScoresProblem(value, used) ?? undefined}
          />
        </>
      )}
      {value && type === "number" && value.is_weighted && (
        <NumberScoringFields
          value={value.number_scoring} onChange={(number_scoring) => change({ number_scoring })} unit={value.unit} scale={used}
          problem={numberScoringProblem(value, used)}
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
          required label={`Minimum score (from ${used.min} to ${used.max})`} value={value.minimum_score ?? ""}
          help={withLock(
            value.score_method === "pairwise" ? `${COMPARISONS_HELP.minimumScore}\n${COMPARISONS_HELP.minimumInPairs}` : COMPARISONS_HELP.minimumScore, lock,
          )}
          onChange={(minimum) => change({ minimum_score: minimum || null })} disabled={held.disabled} hint={lock?.hint ?? (minimumProblem(value, used) || undefined)}
          inputProps={scoreProps}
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
