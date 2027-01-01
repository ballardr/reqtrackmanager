/**
 * Module: modules/decisions/comparisons/TypeTemplateDialog
 *
 * Edits the template of one comparison type: how a new comparison is scored and the evaluation criteria it starts with.
 *
 * Responsibilities: ask where the template comes from (the organisation, the project, none), edit its settings and its
 * criteria in order, and hand back the complete template.
 *
 * Design decisions:
 * - The template is always sent whole, so what is saved is what the dialog showed.
 * - Following the organisation and having no template are separate choices, because a project that wants no criteria must be
 *   able to say so while its organisation has some.
 * - An importance is asked for only in the form the weighting method uses, and a value the method ignores is left out on save.
 *
 * External dependencies: `Modal`, `RowReorder`, the shared form fields, `templateText`.
 */
import { Plus, Trash2 } from "lucide-react";
import { useState } from "react";

import { FieldCaption } from "../../../components/FieldHelp";
import { FormActions } from "../../../components/FormActions";
import { TextAreaField, TextField } from "../../../components/FormFields";
import { FormGrid, FormGridFull } from "../../../components/FormGrid";
import { IconAction } from "../../../components/IconAction";
import { LabeledSelect } from "../../../components/LabeledSelect";
import { Modal } from "../../../components/Modal";
import { RadioGroupField, type RadioOption } from "../../../components/RadioGroupField";
import { flatRows, moveItem } from "../../../components/reorderSlots";
import { ReorderGrip, RowReorder } from "../../../components/RowReorder";
import { useRowKeys } from "../../../hooks/useRowKeys";
import { labelOptions } from "../../../utils/labelOptions";
import { COMPARISONS_HELP } from "./help";
import { EMPTY_TEMPLATE, hasContent } from "./templateText";
import { CRITERION_KIND_LABEL, SCORE_METHOD_LABEL, SCORING_MODE_LABEL, WEIGHTING_METHOD_LABEL } from "./types";
import type { CriterionKind, ScoreMethod, ScoringMode, TemplateCriterion, TypeTemplate, WeightingMethod } from "./types";

/** The highest score a scale can have. */
const MAX_SCALE = 10_000;
const SELECT_WIDTH = "14rem";

/** Where a type's template comes from. */
export type TemplateChoice = "follow" | "own" | "none";

const NEW_CRITERION: TemplateCriterion = {
  label: "", description: null, kind: "weighted", score_method: "scale", weight: null, importance_rank: null, lowest_meaning: null,
  highest_meaning: null,
};

const whole = (text: string, lowest: number) => /^\d+$/.test(text) && Number(text) >= lowest;
const positive = (text: string) => text === "" || (/^\d+(\.\d+)?$/.test(text));

/** A criterion with only what its kind and the weighting method use. */
function usable(criterion: TemplateCriterion, method: WeightingMethod): TemplateCriterion {
  const weighted = criterion.kind === "weighted";
  return {
    ...criterion,
    label: criterion.label.trim(),
    score_method: weighted ? criterion.score_method : "scale",
    weight: weighted && method === "direct" ? criterion.weight : null,
    importance_rank: weighted && method === "ranked" ? criterion.importance_rank : null,
  };
}

/**
 * @param typeName The type's name, for the title.
 * @param template The template in effect, which a new one starts from; null when there is none.
 * @param choice Where it comes from now.
 * @param follows Whether the type can follow the organisation's template (an organisation type seen in a project).
 * @param error The message of the last refused save.
 * @param onSave Receives the choice and, for `own`, the complete template.
 * @param onCancel Closes the dialog.
 */
export function TypeTemplateDialog({ typeName, template, choice: initialChoice, follows, error, onSave, onCancel }: {
  typeName: string;
  template: TypeTemplate | null;
  choice: TemplateChoice;
  follows: boolean;
  error?: string | null;
  onSave: (choice: TemplateChoice, template: TypeTemplate) => void;
  onCancel: () => void;
}) {
  const start = hasContent(template) ? template : EMPTY_TEMPLATE;
  const [choice, setChoice] = useState<TemplateChoice>(initialChoice);
  const [lowest, setLowest] = useState(String(start.scale_min));
  const [highest, setHighest] = useState(String(start.scale_max));
  const [method, setMethod] = useState<WeightingMethod>(start.weighting_method);
  const [mode, setMode] = useState<ScoringMode>(start.scoring_mode);
  const [spread, setSpread] = useState(String(Number(start.spread_threshold)));
  const [criteria, setCriteria] = useState<TemplateCriterion[]>(start.criteria.length > 0 ? start.criteria : [NEW_CRITERION]);
  const rowKeys = useRowKeys(criteria.length);

  const change = (index: number, values: Partial<TemplateCriterion>) =>
    setCriteria((list) => list.map((c, i) => (i === index ? { ...c, ...values } : c)));
  const nameOf = (index: number) => criteria[index]?.label.trim() || `Criterion ${index + 1}`;

  const options: RadioOption<TemplateChoice>[] = [
    ...(follows ? [{ value: "follow" as const, label: "The organisation's template", description: "Later changes to it reach this project." }] : []),
    { value: "own", label: follows ? "A template of this project" : "A template" },
    { value: "none", label: "No template", description: "A new comparison of this type starts without criteria." },
  ];
  const scaleValid = whole(lowest, 0) && whole(highest, 1) && Number(highest) > Number(lowest) && Number(highest) <= MAX_SCALE;
  const valid = choice !== "own" || (
    scaleValid && spread !== "" && positive(spread) && criteria.length > 0
    && criteria.every((c) => c.label.trim() !== "" && positive(c.weight ?? ""))
  );

  function save() {
    onSave(choice, {
      scale_min: Number(lowest), scale_max: Number(highest), weighting_method: method, scoring_mode: mode, spread_threshold: spread,
      criteria: criteria.map((c) => usable(c, method)),
    });
  }

  return (
    <Modal title={`Template of ${typeName}`} onClose={onCancel} size="lg">
      <div className="stack">
        <RadioGroupField
          label="Template" help={follows ? COMPARISONS_HELP.templateUse : COMPARISONS_HELP.templateColumn} value={choice} options={options}
          onChange={setChoice}
        />
        {choice === "own" && (
          <>
            <FormGrid minColumn="14rem">
              <TextField
                required help={COMPARISONS_HELP.scale} label="Lowest score" value={lowest} onChange={setLowest}
                inputProps={{ type: "number", min: 0, max: MAX_SCALE, step: 1 }}
              />
              <TextField
                required help={COMPARISONS_HELP.scale} label="Highest score" value={highest} onChange={setHighest}
                inputProps={{ type: "number", min: 1, max: MAX_SCALE, step: 1 }}
                hint={scaleValid ? undefined : "The highest score is a whole number above the lowest, up to 10,000."}
              />
              <LabeledSelect
                fixedWidth={SELECT_WIDTH} placeholder={null} help={COMPARISONS_HELP.weightingMethod} label="Weighting" value={method}
                onChange={(next) => setMethod(next as WeightingMethod)} options={labelOptions(WEIGHTING_METHOD_LABEL)}
              />
              <LabeledSelect
                fixedWidth={SELECT_WIDTH} placeholder={null} help={COMPARISONS_HELP.scoringMode} label="Scoring" value={mode}
                onChange={(next) => setMode(next as ScoringMode)} options={labelOptions(SCORING_MODE_LABEL)}
              />
              {mode === "independent" && (
                <TextField
                  required help={COMPARISONS_HELP.spreadThreshold} label="Difference to discuss" value={spread} onChange={setSpread}
                  inputProps={{ type: "number", min: 0, step: "any" }}
                />
              )}
            </FormGrid>
            <div className="row" style={{ justifyContent: "space-between" }}>
              <FieldCaption label="Evaluation criteria" help={COMPARISONS_HELP.criteria} required />
              <button type="button" className="btn btn-sm" onClick={() => setCriteria((list) => [...list, NEW_CRITERION])}>
                <Plus /> Add criterion
              </button>
            </div>
            <RowReorder
              rows={flatRows(rowKeys.keys)} nest={false} enabled noun="criterion" labelOf={(id) => nameOf(rowKeys.keys.indexOf(id))}
              onMove={(move) => {
                const from = rowKeys.keys.indexOf(move.id);
                rowKeys.moved(from, move.position);
                setCriteria((list) => moveItem(list, from, move.position));
              }}
            >
              <div className="stack">
                {criteria.map((criterion, index) => {
                  const weighted = criterion.kind === "weighted";
                  return (
                    <section key={rowKeys.keys[index]} className="card stack" data-reorder-row="" aria-label={`Criterion ${index + 1}`}>
                      <div className="row" style={{ justifyContent: "space-between" }}>
                        <span className="row-lead">
                          <ReorderGrip id={rowKeys.keys[index]} />
                          <strong>Criterion {index + 1}</strong>
                        </span>
                        <IconAction
                          label={`Remove ${nameOf(index)}`} disabled={criteria.length === 1}
                          onClick={() => { rowKeys.removed(index); setCriteria((list) => list.filter((_, i) => i !== index)); }}
                        >
                          <Trash2 />
                        </IconAction>
                      </div>
                      <FormGrid minColumn="14rem" legend={false}>
                        <FormGridFull>
                          <TextField helpNotNeeded required label="Name" value={criterion.label} onChange={(label) => change(index, { label })} />
                        </FormGridFull>
                        <LabeledSelect
                          fixedWidth={SELECT_WIDTH} placeholder={null} help={COMPARISONS_HELP.criterionKind} label="Kind" value={criterion.kind}
                          onChange={(kind) => change(index, { kind: kind as CriterionKind })} options={labelOptions(CRITERION_KIND_LABEL)}
                        />
                        {weighted && (
                          <LabeledSelect
                            fixedWidth={SELECT_WIDTH} placeholder={null} help={COMPARISONS_HELP.scoreMethod} label="How options are scored"
                            value={criterion.score_method} onChange={(next) => change(index, { score_method: next as ScoreMethod })}
                            options={labelOptions(SCORE_METHOD_LABEL)}
                          />
                        )}
                        {weighted && method === "direct" && (
                          <TextField
                            help={COMPARISONS_HELP.weight} label="Weight" value={criterion.weight ?? ""}
                            onChange={(weight) => change(index, { weight: weight || null })} inputProps={{ type: "number", min: 0, step: "any" }}
                          />
                        )}
                        {weighted && method === "ranked" && (
                          <TextField
                            help={COMPARISONS_HELP.rank} label="Order of importance" value={criterion.importance_rank?.toString() ?? ""}
                            onChange={(rank) => change(index, { importance_rank: whole(rank, 1) ? Number(rank) : null })}
                            inputProps={{ type: "number", min: 1, step: 1 }}
                          />
                        )}
                        <FormGridFull>
                          <TextAreaField
                            markdown="math" helpNotNeeded label="Description" value={criterion.description ?? ""}
                            onChange={(description) => change(index, { description: description || null })}
                          />
                        </FormGridFull>
                        {weighted && criterion.score_method === "scale" && (
                          <>
                            <TextField
                              help={COMPARISONS_HELP.lowestMeaning} label="Meaning of the lowest score" value={criterion.lowest_meaning ?? ""}
                              onChange={(text) => change(index, { lowest_meaning: text || null })}
                            />
                            <TextField
                              help={COMPARISONS_HELP.highestMeaning} label="Meaning of the highest score" value={criterion.highest_meaning ?? ""}
                              onChange={(text) => change(index, { highest_meaning: text || null })}
                            />
                          </>
                        )}
                      </FormGrid>
                    </section>
                  );
                })}
              </div>
            </RowReorder>
          </>
        )}
        <FormActions error={error} onCancel={onCancel} onSave={save} saveDisabled={!valid} />
      </div>
    </Modal>
  );
}
