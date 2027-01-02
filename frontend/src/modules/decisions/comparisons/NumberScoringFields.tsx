/**
 * Module: modules/decisions/comparisons/NumberScoringFields
 *
 * How the number of a criterion with a weight becomes a score: the method, and the ranges, reference numbers or scores it needs.
 *
 * Design decisions: a range states only its upper limit, so ranges can neither overlap nor leave a gap, and the last one has none.
 *
 * External dependencies: the shared form fields, `RadioGroupField`, `criterionSettings`.
 */
import { Plus, Trash2 } from "lucide-react";

import { FieldCaption } from "../../../components/FieldHelp";
import { InlineTextInput, TextField } from "../../../components/FormFields";
import { FormGridFull } from "../../../components/FormGrid";
import { IconAction } from "../../../components/IconAction";
import { LabeledSelect } from "../../../components/LabeledSelect";
import { RadioGroupField, type RadioOption } from "../../../components/RadioGroupField";
import type { AssessmentScale, NumberRange, NumberScoring, NumberScoringMethod } from "../../../utils/assessment";
import { labelOptions } from "../../../utils/labelOptions";
import { MAX_RANGES, MIN_RANGES, startScoring } from "./criterionSettings";
import { COMPARISONS_HELP } from "./help";
import { NUMBER_SCORING_LABEL } from "./types";
import "./matrix.css";

const METHODS: RadioOption<NumberScoringMethod | "">[] = [
  { value: "ranges", label: NUMBER_SCORING_LABEL.ranges, description: "Each range of numbers has a score, such as 4 for up to 10." },
  { value: "proportion", label: NUMBER_SCORING_LABEL.proportion, description: "One number gets the lowest score, another the highest, and those between them their share." },
  { value: "order", label: NUMBER_SCORING_LABEL.order, description: "The best number, the worst and all others have one score each." },
];
const BEST_LABEL = { lowest: "The lowest number", highest: "The highest number" } as const;

/**
 * @param value The settings; null until a method is chosen.
 * @param onChange Receives the settings.
 * @param unit The criterion's unit.
 * @param scale The scale the scores are on.
 * @param problem What is wrong with the settings; an empty text or null for nothing to say.
 */
export function NumberScoringFields({ value, onChange, unit, scale, problem }: {
  value: NumberScoring | null;
  onChange: (value: NumberScoring) => void;
  unit: string | null;
  scale: AssessmentScale;
  problem: string | null;
}) {
  const change = (values: Partial<NumberScoring>) => value && onChange({ ...value, ...values });
  const ranges = value?.ranges ?? [];
  const setRange = (index: number, values: Partial<NumberRange>) => change({ ranges: ranges.map((r, i) => (i === index ? { ...r, ...values } : r)) });
  const note = unit ? ` (${unit})` : "";
  const scoreProps = { type: "number", min: scale.min, max: scale.max, step: "any" } as const;
  return (
    <>
      <FormGridFull>
        <RadioGroupField
          required label="How the number is scored" help={COMPARISONS_HELP.numberScoring} value={value?.method ?? ""} options={METHODS}
          onChange={(method) => method && onChange(startScoring(method, value, scale))}
        />
      </FormGridFull>
      {value?.method === "ranges" && (
        <FormGridFull>
          <div className="stack">
            <FieldCaption required label="Ranges" help={COMPARISONS_HELP.numberRanges} />
            <div className="definition-grid number-ranges" role="group" aria-label="Ranges">
              <span className="definition-grid__head">Up to and including{note}</span>
              <span className="definition-grid__head">Score (from {scale.min} to {scale.max})</span>
              <span className="definition-grid__head" aria-hidden="true" />
              {ranges.map(({ up_to: limit, score }, index) => (
                <div key={index} className="definition-grid__row">
                  <div className="definition-grid__cell">
                    {limit === null ? <span>Every number above</span> : (
                      <InlineTextInput type="number" ariaLabel={`Upper limit of range ${index + 1}`} value={limit} onChange={(text) => setRange(index, { up_to: text })} />
                    )}
                  </div>
                  <div className="definition-grid__cell">
                    <InlineTextInput type="number" ariaLabel={`Score of range ${index + 1}`} value={score} onChange={(text) => setRange(index, { score: text })} />
                  </div>
                  <div className="definition-grid__actions">
                    {limit !== null && (
                      <IconAction
                        label={`Remove range ${index + 1}`} disabled={ranges.length <= MIN_RANGES}
                        onClick={() => change({ ranges: ranges.filter((_, i) => i !== index) })}
                      >
                        <Trash2 />
                      </IconAction>
                    )}
                  </div>
                </div>
              ))}
            </div>
            <div>
              <button
                type="button" className="btn btn-sm" disabled={ranges.length >= MAX_RANGES}
                onClick={() => change({ ranges: [...ranges.slice(0, -1), { up_to: "", score: "" }, ...ranges.slice(-1)] })}
              >
                <Plus /> Add range
              </button>
            </div>
          </div>
        </FormGridFull>
      )}
      {value?.method === "proportion" && (
        <>
          <TextField
            required label={`Number that scores ${scale.min}${note}`} help={COMPARISONS_HELP.proportionLowest} value={value.lowest_at ?? ""}
            onChange={(text) => change({ lowest_at: text })} inputProps={{ type: "number", step: "any" }}
          />
          <TextField
            required label={`Number that scores ${scale.max}${note}`} help={COMPARISONS_HELP.proportionHighest} value={value.highest_at ?? ""}
            onChange={(text) => change({ highest_at: text })} inputProps={{ type: "number", step: "any" }}
          />
        </>
      )}
      {value?.method === "order" && (
        <>
          <LabeledSelect
            required fixedWidth="14rem" label="Best number" help={COMPARISONS_HELP.numberBest} value={value.best ?? ""}
            onChange={(best) => change({ best: best === "" ? null : best as "lowest" | "highest" })} options={labelOptions(BEST_LABEL)}
          />
          <TextField
            required label="Score of the best number" help={COMPARISONS_HELP.orderTop} value={value.top ?? ""} onChange={(top) => change({ top })}
            inputProps={scoreProps}
          />
          <TextField
            required label="Score of the others" help={COMPARISONS_HELP.orderMiddle} value={value.middle ?? ""} onChange={(middle) => change({ middle })}
            inputProps={scoreProps}
          />
          <TextField
            required label="Score of the worst number" help={COMPARISONS_HELP.orderBottom} value={value.bottom ?? ""} onChange={(bottom) => change({ bottom })}
            inputProps={scoreProps}
          />
        </>
      )}
      {problem && <FormGridFull><span role="status" style={{ color: "var(--color-danger)" }}>{problem}</span></FormGridFull>}
    </>
  );
}
