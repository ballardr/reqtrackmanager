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
 * - A criterion the organisation enforces stays in a project's template, with what it fixes shown and unavailable. Its minimum score
 *   follows the scale of the template.
 *
 * External dependencies: `Modal`, `RowReorder`, `CriterionSettingsFields`, `templateText`.
 */
import { Plus, Trash2 } from "lucide-react";
import { useState } from "react";

import { FieldCaption } from "../../../components/FieldHelp";
import { FormActions } from "../../../components/FormActions";
import { CheckboxField, TextAreaField, TextField } from "../../../components/FormFields";
import { FormGrid, FormGridFull } from "../../../components/FormGrid";
import { IconAction } from "../../../components/IconAction";
import { LabeledSelect } from "../../../components/LabeledSelect";
import { Modal } from "../../../components/Modal";
import { RadioGroupField, type RadioOption } from "../../../components/RadioGroupField";
import { flatRows, moveItem } from "../../../components/reorderSlots";
import { ReorderGrip, RowReorder } from "../../../components/RowReorder";
import { useRowKeys } from "../../../hooks/useRowKeys";
import { labelOptions } from "../../../utils/labelOptions";
import { CriterionSettingsFields } from "./CriterionSettingsFields";
import { isScale, MAX_SCALE, SCALE_HINT, settingsOf, settingsProblem, usedSettings, usualSettings } from "./criterionSettings";
import type { CriterionForm, CriterionSettings } from "./criterionSettings";
import { onOtherScale, ORGANISATION_LOCK, withLock } from "./enforcedText";
import { COMPARISONS_HELP } from "./help";
import { EMPTY_TEMPLATE, hasContent } from "./templateText";
import { SCORING_MODE_LABEL, WEIGHTING_METHOD_LABEL } from "./types";
import type { ScoringMode, TemplateCriterion, TypeTemplate, WeightingMethod } from "./types";

const SELECT_WIDTH = "14rem";

/** Where a type's template comes from. */
export type TemplateChoice = "follow" | "own" | "none";

/** A criterion of the template while it is edited. */
type CriterionDraft = Omit<TemplateCriterion, keyof CriterionSettings> & CriterionForm;

const draftOf = (c: TemplateCriterion): CriterionDraft => ({ ...c, ...settingsOf(c) });

const NEW_CRITERION: CriterionDraft = {
  ...settingsOf(usualSettings("scale")), label: "", description: null, weight: null, importance_rank: null, lowest_meaning: null, highest_meaning: null,
  is_enforced: false, enforced_by_organization: false,
};

const whole = (text: string, lowest: number) => /^\d+$/.test(text) && Number(text) >= lowest;
const positive = (text: string) => text === "" || (/^\d+(\.\d+)?$/.test(text));

/** A criterion with only what its type and the weighting method use. */
function usable(draft: CriterionDraft, method: WeightingMethod): TemplateCriterion {
  const settings = usedSettings(draft);
  const weighted = settings.is_weighted;
  return {
    ...settings, label: draft.label.trim(), description: draft.description, lowest_meaning: draft.lowest_meaning, highest_meaning: draft.highest_meaning,
    is_enforced: draft.is_enforced, enforced_by_organization: draft.enforced_by_organization,
    weight: weighted && method === "direct" ? draft.weight : null, importance_rank: weighted && method === "ranked" ? draft.importance_rank : null,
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
  const [criteria, setCriteria] = useState<CriterionDraft[]>(() => {
    if (start.criteria.length === 0) return [NEW_CRITERION];
    // While the project follows the organisation, every rule in the template is the organisation's.
    return start.criteria.map((c) => ({ ...draftOf(c), ...(initialChoice === "follow" && { enforced_by_organization: c.is_enforced }) }));
  });
  const rowKeys = useRowKeys(criteria.length);

  const change = (index: number, values: Partial<CriterionDraft>) =>
    setCriteria((list) => list.map((c, i) => (i === index ? { ...c, ...values } : c)));
  const nameOf = (index: number) => criteria[index]?.label.trim() || `Criterion ${index + 1}`;

  const byOrganization = criteria.some((c) => c.enforced_by_organization);
  const options: RadioOption<TemplateChoice>[] = [
    ...(follows ? [{ value: "follow" as const, label: "The organisation's template", description: "Later changes to it reach this project." }] : []),
    { value: "own", label: follows ? "A template of this project" : "A template" },
    { value: "none", label: "No template", description: byOrganization ? "A new comparison of this type starts with the organisation's enforced criteria only." : "A new comparison of this type starts without criteria." },
  ];
  const scaleValid = isScale(lowest, highest);
  const scale = { min: Number(lowest), max: Number(highest) };
  /** The settings of a criterion as they are stored: the minimum the organisation enforces is at the same place of this scale. */
  const settled = (c: CriterionDraft): CriterionDraft => (
    c.enforced_by_organization && c.own_scale === null && c.minimum_score !== null && scaleValid
      ? { ...c, minimum_score: onOtherScale(c.minimum_score, { min: start.scale_min, max: start.scale_max }, scale) } : c
  );
  const valid = choice !== "own" || (
    scaleValid && spread !== "" && positive(spread) && criteria.length > 0
    && criteria.every((c) => c.label.trim() !== "" && positive(c.weight ?? "") && settingsProblem(settled(c), scale) === null)
  );

  function save() {
    onSave(choice, {
      scale_min: Number(lowest), scale_max: Number(highest), weighting_method: method, scoring_mode: mode, spread_threshold: spread,
      criteria: criteria.map((c) => usable(settled(c), method)),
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
                required help={COMPARISONS_HELP.defaultScale} label="Lowest score" value={lowest} onChange={setLowest}
                inputProps={{ type: "number", min: 0, max: MAX_SCALE, step: 1 }}
              />
              <TextField
                required help={COMPARISONS_HELP.defaultScale} label="Highest score" value={highest} onChange={setHighest}
                inputProps={{ type: "number", min: 1, max: MAX_SCALE, step: 1 }}
                hint={scaleValid ? undefined : SCALE_HINT}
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
                  const { is_weighted: weighted } = usedSettings(criterion);
                  const lock = criterion.enforced_by_organization ? ORGANISATION_LOCK : undefined;
                  return (
                    <section key={rowKeys.keys[index]} className="card stack" data-reorder-row="" aria-label={`Criterion ${index + 1}`}>
                      <div className="row" style={{ justifyContent: "space-between" }}>
                        <span className="row-lead">
                          <ReorderGrip id={rowKeys.keys[index]} />
                          <strong>Criterion {index + 1}</strong>
                        </span>
                        <IconAction
                          label={`Remove ${nameOf(index)}`} disabled={criteria.length === 1 || lock !== undefined} help={lock?.reason}
                          onClick={() => { rowKeys.removed(index); setCriteria((list) => list.filter((_, i) => i !== index)); }}
                        >
                          <Trash2 />
                        </IconAction>
                      </div>
                      <FormGrid minColumn="14rem" legend={false}>
                        <FormGridFull>
                          <TextField
                            {...(lock ? { help: lock.reason } : { helpNotNeeded: true })} required label="Name" value={criterion.label} disabled={lock !== undefined}
                            hint={lock?.hint} onChange={(label) => change(index, { label })}
                          />
                        </FormGridFull>
                        <CriterionSettingsFields
                          value={settled(criterion)} lock={lock} onChange={(settings) => settings && change(index, settings)} scale={scale}
                          isIndependent={mode === "independent"} isNew
                        />
                        <CheckboxField
                          heading="Enforced" label="Every comparison of this type has it" help={withLock(COMPARISONS_HELP.enforced, lock)}
                          checked={criterion.is_enforced} disabled={lock !== undefined} hint={lock?.hint}
                          onChange={(is_enforced) => change(index, { is_enforced })}
                        />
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
                        {criterion.criterion_type === "scale" && criterion.score_method === "scale" && (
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
