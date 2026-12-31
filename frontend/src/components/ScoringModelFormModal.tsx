/**
 * Module: components/ScoringModelFormModal
 *
 * The create/edit dialog for a scoring model an organisation or project defines: a name, how the axes combine, and how
 * the model uses each axis it can see. A product multiplies or divides by each axis (with an exponent for its
 * strength); a weighted sum adds each axis by an importance percentage totalling 100, optionally counting a lower
 * level as better, and may divide the sum by an axis (as Weighted Shortest Job First divides by job size). The
 * percentages are typed, or calculated from pairwise comparison of the summed axes (`PairwiseJudgements`), whose answers are
 * stored with the model; going back to typing them discards the answers after a confirmation. The checks
 * mirror the server's so the person sees why Save is unavailable; the server re-checks. Saving is the caller's.
 */
import { useState } from "react";

import type { ScoringAxis, ScoringModel, ScoringModelInput } from "../api/scoring";
import { useStrings } from "../context/TerminologyContext";
import { evaluatePairwise, toPercentages, type PairwiseJudgement } from "../utils/pairwise";
import { ChoiceButtons } from "./ChoiceButtons";
import { ConfirmDialog } from "./ConfirmDialog";
import { FormActions } from "./FormActions";
import { CheckboxField, TextField } from "./FormFields";
import { LabeledSelect } from "./LabeledSelect";
import { Modal } from "./Modal";
import { PairwiseJudgements } from "./PairwiseJudgements";

type Combination = ScoringModelInput["combination"];
type ImportanceMethod = "direct" | "pairwise";
type Role = "none" | "multiply" | "divide" | "sum";

interface AxisDraft {
  role: Role;
  exponent: string;
  importance: string;
  lowerIsBetter: boolean;
}

const COMBINATION_LABEL: Record<Combination, string> = { product: "Product", weighted_sum: "Weighted sum" };
const ROLE_LABEL: Record<Role, string> = { none: "Not used", multiply: "Multiply by", divide: "Divide by", sum: "Add" };
const PRODUCT_ROLES: Role[] = ["none", "multiply", "divide"];
const SUM_ROLES: Role[] = ["none", "sum", "divide"];

/** The draft for one axis, read from the model being edited (or blank when defining a new one). */
function draftFor(axis: ScoringAxis, model?: ScoringModel): AxisDraft {
  const blank: AxisDraft = { role: "none", exponent: "1", importance: "", lowerIsBetter: false };
  if (!model) return blank;
  if (model.combination === "weighted_sum") {
    if (model.divisor_axis_keys?.includes(axis.key)) return { ...blank, role: "divide" };
    return model.axis_keys.includes(axis.key)
      ? { role: "sum", exponent: "1", importance: String(model.importance?.[axis.key] ?? ""), lowerIsBetter: !!model.inverted_axis_keys?.includes(axis.key) }
      : blank;
  }
  const exponent = String(model.exponents?.[axis.key] ?? 1);
  if (model.axis_keys.includes(axis.key)) return { ...blank, role: "multiply", exponent };
  if (model.divisor_axis_keys?.includes(axis.key)) return { ...blank, role: "divide", exponent };
  return blank;
}

/** The answers that compare two axes the model still adds; one about an axis left out is kept in the form only. */
function applicableJudgements(judgements: PairwiseJudgement[], summed: ScoringAxis[]): PairwiseJudgement[] {
  const keys = new Set(summed.map((axis) => axis.key));
  return judgements.filter((j) => keys.has(j.preferred) && keys.has(j.other));
}

/**
 * The model the drafts describe, or the reason it cannot be saved yet.
 * @param judgements The answers the importances are calculated from; null when they are typed.
 * @param needsMore The message for answers that do not connect every axis, given the names of the axes not connected.
 * @returns `{ input }` when valid, else `{ problem }` naming what to fix (empty while the person has not started).
 */
function buildModel(
  label: string, combination: Combination, axes: ScoringAxis[], drafts: Record<string, AxisDraft>,
  judgements: PairwiseJudgement[] | null, needsMore: (names: string) => string,
): { problem: string; input?: ScoringModelInput } {
  const used = axes.filter((a) => drafts[a.key].role !== "none");
  if (!label.trim()) return { problem: "" };
  if (combination === "product" && !used.some((a) => drafts[a.key].role === "multiply")) {
    return { problem: "Multiply by at least one axis." };
  }
  if (combination === "weighted_sum" && !used.some((a) => drafts[a.key].role === "sum")) return { problem: "Add at least one axis." };
  const modelAxes: ScoringModelInput["axes"] = [];
  let total = 0;
  for (const axis of used) {
    const d = drafts[axis.key];
    if (combination === "product") {
      const exponent = Number(d.exponent);
      if (!(exponent > 0 && exponent <= 10)) return { problem: `${axis.label}: the exponent must be above 0 and at most 10.` };
      modelAxes.push({ axis_key: axis.key, role: d.role === "divide" ? "divide" : "multiply", exponent });
    } else if (d.role === "divide") {
      modelAxes.push({ axis_key: axis.key, role: "divide" });
    } else if (judgements) {
      modelAxes.push({ axis_key: axis.key, role: "sum", lower_is_better: d.lowerIsBetter });
    } else {
      const importance = Number(d.importance);
      if (!(importance > 0 && importance <= 100)) return { problem: `${axis.label}: the importance must be above 0 and at most 100.` };
      total += importance;
      modelAxes.push({ axis_key: axis.key, role: "sum", importance, lower_is_better: d.lowerIsBetter });
    }
  }
  if (combination === "weighted_sum" && judgements) {
    const { missing } = evaluatePairwise(used.filter((a) => drafts[a.key].role === "sum").map((a) => a.key), judgements);
    if (missing.length > 0) return { problem: needsMore(axes.filter((a) => missing.includes(a.key)).map((a) => a.label).join(", ")) };
    return { problem: "", input: { label: label.trim(), combination, axes: modelAxes, pairwise_judgements: judgements } };
  }
  if (combination === "weighted_sum" && Math.abs(total - 100) > 0.01) return { problem: `Importance totals ${total}%; it must total 100%.` };
  return { problem: "", input: { label: label.trim(), combination, axes: modelAxes } };
}

/**
 * @param initial The model being edited; omit to define a new one.
 * @param axes The axes the tier can see (any may be used).
 * @param error A save error to show beside the actions.
 * @param onCancel Closes the dialog.
 * @param onSave Called with the model to save.
 */
export function ScoringModelFormModal({
  initial, axes, error, onCancel, onSave,
}: {
  initial?: ScoringModel;
  axes: ScoringAxis[];
  error?: string | null;
  onCancel: () => void;
  onSave: (input: ScoringModelInput) => void;
}) {
  const strings = useStrings();
  const [label, setLabel] = useState(initial?.label ?? "");
  const [combination, setCombination] = useState<Combination>(initial?.combination ?? "product");
  const [drafts, setDrafts] = useState<Record<string, AxisDraft>>(() => Object.fromEntries(axes.map((a) => [a.key, draftFor(a, initial)])));
  const [method, setMethod] = useState<ImportanceMethod>(initial?.pairwise_judgements ? "pairwise" : "direct");
  const [judgements, setJudgements] = useState<PairwiseJudgement[]>(initial?.pairwise_judgements ?? []);
  /** The change that waits for the person to confirm that the answers are discarded. */
  const [discarding, setDiscarding] = useState<"direct" | "product" | null>(null);
  const state = JSON.stringify([label, combination, drafts, method, judgements]);
  const [opened] = useState(state);

  const summed = axes.filter((axis) => combination === "weighted_sum" && drafts[axis.key].role === "sum");
  const applicable = applicableJudgements(judgements, summed);
  const pairwise = combination === "weighted_sum" && method === "pairwise";

  /** Goes back to typed percentages, starting from the calculated ones. */
  function enterDirectly() {
    const { weights } = evaluatePairwise(summed.map((axis) => axis.key), applicable);
    if (weights && applicable.length > 0) {
      const percentages = toPercentages(weights);
      setDrafts((all) => Object.fromEntries(Object.entries(all).map(([key, d]) => [
        key, key in percentages ? { ...d, importance: String(percentages[key]) } : d,
      ])));
    }
    setMethod("direct");
    setJudgements([]);
  }

  function applyCombination(next: Combination) {
    setCombination(next);
    // A role belongs to one combination; keep the axes a person picked by mapping them across.
    setDrafts((all) => Object.fromEntries(Object.entries(all).map(([key, d]) => [
      key, { ...d, role: d.role === "none" || d.role === "divide" ? d.role : next === "product" ? "multiply" : "sum" },
    ])));
  }
  const changeCombination = (next: Combination) => (
    pairwise && judgements.length > 0 && next === "product" ? setDiscarding("product") : applyCombination(next)
  );
  function changeMethod(next: ImportanceMethod) {
    if (next === "pairwise") setMethod(next);
    else if (judgements.length > 0) setDiscarding("direct");
    else enterDirectly();
  }
  const patch = (key: string, change: Partial<AxisDraft>) => setDrafts((all) => ({ ...all, [key]: { ...all[key], ...change } }));

  const built = buildModel(label, combination, axes, drafts, pairwise ? applicable : null, strings.pairwise.needsMore);
  const roles = combination === "product" ? PRODUCT_ROLES : SUM_ROLES;

  return (
    <Modal title={initial ? "Edit scoring model" : "Add a scoring model"} onClose={onCancel} size="lg" dirty={state !== opened}>
      <div className="stack">
        <TextField label="Name" required value={label} onChange={setLabel} help={strings.help.scoringModelName} inputProps={{ maxLength: 100 }} />
        <LabeledSelect
          label="Combination" value={combination} placeholder={null} help={strings.help.scoringModelCombination}
          options={(Object.keys(COMBINATION_LABEL) as Combination[]).map((c) => ({ value: c, label: COMBINATION_LABEL[c] }))}
          onChange={(c) => changeCombination(c as Combination)}
        />
        {(summed.length > 1 || pairwise) && (
          <ChoiceButtons<ImportanceMethod>
            label={strings.pairwise.share} value={method} help={strings.help.scoringImportanceMethod} onChange={changeMethod}
            options={[{ value: "direct", label: strings.pairwise.direct }, { value: "pairwise", label: strings.pairwise.title }]}
          />
        )}
        <fieldset className="stack" style={{ border: 0, padding: 0, margin: 0 }}>
          <legend><strong>Axes</strong></legend>
          {axes.map((axis) => {
            const d = drafts[axis.key];
            return (
              <div key={axis.key} className="row" style={{ gap: "var(--space-4)", alignItems: "flex-end", flexWrap: "wrap" }}>
                <strong style={{ minWidth: "10rem" }}>{axis.label}</strong>
                <LabeledSelect
                  label="Used as" ariaLabel={`${axis.label} role`} value={d.role} placeholder={null} help={strings.help.scoringModelRole}
                  options={roles.map((r) => ({ value: r, label: ROLE_LABEL[r] }))} onChange={(role) => patch(axis.key, { role: role as Role })}
                />
                {combination === "product" && d.role !== "none" && (
                  <TextField
                    label="Exponent" ariaLabel={`${axis.label} exponent`} value={d.exponent} help={strings.help.scoringModelExponent}
                    onChange={(exponent) => patch(axis.key, { exponent })} inputProps={{ type: "number", min: 0.1, max: 10, step: 0.1 }}
                  />
                )}
                {combination === "weighted_sum" && d.role === "sum" && (
                  <>
                    {!pairwise && (
                      <TextField
                        label="Importance (%)" ariaLabel={`${axis.label} importance`} value={d.importance} help={strings.help.scoringModelImportance}
                        onChange={(importance) => patch(axis.key, { importance })} inputProps={{ type: "number", min: 0.1, max: 100, step: "any" }}
                      />
                    )}
                    <CheckboxField
                      label="Lower is better" ariaLabel={`${axis.label} lower is better`} checked={d.lowerIsBetter}
                      help={strings.help.scoringModelLowerBetter} onChange={(lowerIsBetter) => patch(axis.key, { lowerIsBetter })}
                    />
                  </>
                )}
              </div>
            );
          })}
        </fieldset>
        {pairwise && summed.length > 1 && (
          <PairwiseJudgements
            items={summed.map((axis) => ({ key: axis.key, label: axis.label }))} judgements={applicable}
            onChange={(next) => setJudgements([...judgements.filter((j) => !applicable.includes(j)), ...next])}
          />
        )}
        {built.problem && <span className="text-muted" role="status">{built.problem}</span>}
        <FormActions error={error} onCancel={onCancel} saveDisabled={!built.input} onSave={() => built.input && onSave(built.input)} />
      </div>
      {discarding && (
        <ConfirmDialog
          title={strings.pairwise.discardTitle} confirmLabel={strings.pairwise.discard} onCancel={() => setDiscarding(null)}
          message={discarding === "direct" ? strings.pairwise.discardToDirect : strings.pairwise.discardToProduct}
          onConfirm={() => {
            enterDirectly();
            if (discarding === "product") applyCombination("product");
            setDiscarding(null);
          }}
        />
      )}
    </Modal>
  );
}
