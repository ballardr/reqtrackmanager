/**
 * Module: modules/decisions/comparisons/ComparisonEvaluatorsTab
 *
 * The Evaluators tab of a comparison scored independently: the reader's own scores first, then who evaluates, what each scores and
 * who has submitted.
 *
 * Responsibilities: add, assign, remove, withdraw and reinstate evaluators; open the scores for moderation, and reopen them.
 *
 * Design decisions: nobody is told what another evaluator entered, only whether they have submitted, until the scores are opened.
 *
 * External dependencies: `EvaluatorScores`, `EvaluatorDialogs`, `partsApi`.
 */
import { useState } from "react";

import type { OrgUser } from "../../../api/types";
import { ActionMenu, type ActionMenuItem } from "../../../components/ActionMenu";
import { CellText } from "../../../components/CellText";
import { CommentConfirmDialog } from "../../../components/CommentConfirmDialog";
import { ConfirmDialog } from "../../../components/ConfirmDialog";
import { DetailCard } from "../../../components/DetailCard";
import { DirectoryTable } from "../../../components/DirectoryTable";
import { FilteredRows } from "../../../components/FilteredRows";
import { PrincipalBadge } from "../../../components/PrincipalBadge";
import { cycleSort, type SortState } from "../../../components/sortState";
import { sortRows } from "../../../utils/sortRows";
import { AddEvaluatorDialog, EvaluatorCriteriaDialog, OpenScoresDialog, ReopenScoresDialog } from "./EvaluatorDialogs";
import { EvaluatorScores } from "./EvaluatorScores";
import { isEnteredOnce } from "./criterionSettings";
import { COMPARISONS_HELP } from "./help";
import { SCORING_STAGE_LABEL } from "./partTypes";
import type { Evaluator, Evaluators } from "./partTypes";
import {
  addEvaluators, assignEvaluator, openScoring, reinstateEvaluator, removeEvaluator, reopenScoring, withdrawEvaluator,
} from "./partsApi";
import type { Comparison, Criteria } from "./types";
import { usePartsWrite } from "./usePartsWrite";

const SEARCH_ABOVE = 10;

type Open = { kind: "add" | "open" | "reopen" } | { kind: "criteria" | "remove" | "withdraw"; evaluator: Evaluator };

/** Whether an evaluator has submitted, in words. */
function stateOf(evaluator: Evaluator): string {
  if (evaluator.withdrawn_at) return `Withdrawn on ${new Date(evaluator.withdrawn_at).toLocaleDateString()}`;
  return evaluator.submitted_at ? `Submitted on ${new Date(evaluator.submitted_at).toLocaleDateString()}` : "Not submitted";
}

/**
 * @param projectId The comparison's project.
 * @param comparison / criteria / evaluators What is shown.
 * @param orgUsers / organizationId Where an evaluator is chosen from.
 * @param onChanged Called after a change of who scores or whether the scores are open.
 * @param onEvaluatorsChanged Called after a change that touches only the evaluators.
 */
export function ComparisonEvaluatorsTab({ projectId, comparison, criteria, evaluators, orgUsers, organizationId, onChanged, onEvaluatorsChanged }: {
  projectId: string;
  comparison: Comparison;
  criteria: Criteria;
  evaluators: Evaluators;
  orgUsers: OrgUser[];
  organizationId: string;
  onChanged: () => void;
  onEvaluatorsChanged: () => void;
}) {
  const write = usePartsWrite(onChanged);
  const [open, setOpen] = useState<Open | null>(null);
  const [search, setSearch] = useState("");
  const [sort, setSort] = useState<SortState | null>(null);
  const close = () => { setOpen(null); write.clear(); };
  const scoring = evaluators.scoring_stage === "scoring";
  const moderates = evaluators.may_moderate && !comparison.is_locked;
  const manages = (evaluators.may_moderate || evaluators.may_edit) && !comparison.is_locked;
  const active = evaluators.items.filter((e) => !e.withdrawn_at);
  const waiting = active.filter((e) => !e.submitted_at);
  const scored = criteria.items.filter((c) => !isEnteredOnce(c));
  const nameOf = new Map(criteria.items.map((c) => [c.id, c.label]));
  const criteriaText = (e: Evaluator) => (e.all_criteria ? "Every criterion" : e.criterion_ids.map((id) => nameOf.get(id) ?? "").join(", ") || "None");

  const actionsOf = (evaluator: Evaluator): ActionMenuItem[] => [
    ...(manages && scoring && !evaluator.withdrawn_at ? [{ label: "Change criteria…", onSelect: () => setOpen({ kind: "criteria" as const, evaluator }) }] : []),
    ...(moderates && evaluator.withdrawn_at ? [{
      label: "Reinstate", onSelect: () => void write.run(() => reinstateEvaluator(projectId, comparison.id, evaluator.id), "Evaluator reinstated."),
    }] : []),
    ...(moderates && !evaluator.withdrawn_at ? [{ label: "Withdraw…", onSelect: () => setOpen({ kind: "withdraw" as const, evaluator }) }] : []),
    ...(manages && scoring && !evaluator.submitted_at ? [{ label: "Remove…", danger: true, onSelect: () => setOpen({ kind: "remove" as const, evaluator }) }] : []),
  ];

  return (
    <>
      {evaluators.items.filter((e) => e.is_own && !e.withdrawn_at).map((evaluator) => (
        <EvaluatorScores
          key={evaluator.id} projectId={projectId} comparison={comparison} criteria={criteria} evaluator={evaluator} onChanged={onEvaluatorsChanged}
        />
      ))}
      <DetailCard
        heading="Evaluators" help={COMPARISONS_HELP.evaluators}
        action={(
          <div className="row">
            {moderates && (
              <button type="button" className="btn btn-sm" onClick={() => setOpen({ kind: scoring ? "open" : "reopen" })}>
                {scoring ? "Open scores…" : "Reopen scoring…"}
              </button>
            )}
            {manages && scoring && <button type="button" className="btn btn-sm" onClick={() => setOpen({ kind: "add" })}>Add evaluator…</button>}
          </div>
        )}
      >
        {evaluators.scoring_stage && (
          <p style={{ margin: 0, overflowWrap: "anywhere" }}>
            {SCORING_STAGE_LABEL[evaluators.scoring_stage]}.
            {evaluators.opened_at && ` Opened on ${new Date(evaluators.opened_at).toLocaleString()}${evaluators.opened_by_name ? ` by ${evaluators.opened_by_name}` : ""}.`}
            {evaluators.opened_reason && ` Reason: ${evaluators.opened_reason}`}
          </p>
        )}
        <FilteredRows
          sectionKey="comparison-evaluators" rows={evaluators.items} noun="evaluators" search={search} onSearch={setSearch} searchAbove={SEARCH_ABOVE}
          searchPlaceholder="Search by evaluator or criterion" searchText={(e) => [e.evaluator.label, criteriaText(e)]}
        >
          {(matching) => (
            <DirectoryTable
              ariaLabel="Evaluators" rowKey={(e) => e.id} sort={sort} onSort={(key) => setSort(cycleSort(sort, key))}
              emptyState={<p className="text-muted">Nobody scores this comparison yet.</p>}
              rows={sortRows(matching, sort, { evaluator: (e) => e.evaluator.label, criteria: criteriaText, state: stateOf })}
              columns={[
                { key: "evaluator", label: "Evaluator", sortable: true, render: (e) => <PrincipalBadge principal={e.evaluator} /> },
                { key: "criteria", label: "Criteria", sortable: true, render: (e) => <CellText lines={3}>{criteriaText(e)}</CellText> },
                {
                  key: "state", label: "State", sortable: true,
                  render: (e) => (
                    <>
                      {stateOf(e)}
                      {e.withdrawn_reason && <CellText lines={3} className="text-muted">{e.withdrawn_reason}</CellText>}
                    </>
                  ),
                },
                ...(manages ? [{
                  key: "actions", label: "Actions", fixedWidth: "4.5rem",
                  render: (e: Evaluator) => {
                    const items = actionsOf(e);
                    return items.length > 0 && <ActionMenu size="sm" triggerLabel={`Actions for ${e.evaluator.label}`} items={items} />;
                  },
                }] : []),
              ]}
            />
          )}
        </FilteredRows>
      </DetailCard>

      {open?.kind === "add" && (
        <AddEvaluatorDialog
          criteria={scored} orgUsers={orgUsers} organizationId={organizationId} projectId={projectId} error={write.error} onClose={close}
          onSave={async (values) => {
            const added = await write.submit(() => addEvaluators(projectId, comparison.id, values), ({ evaluator_ids: ids }) => (
              ids.length === 1 ? "Evaluator added." : `${ids.length} evaluators added.`
            ));
            if (added) close();
          }}
        />
      )}
      {open?.kind === "criteria" && (
        <EvaluatorCriteriaDialog
          evaluator={open.evaluator} criteria={scored} error={write.error} onClose={close}
          onSave={async (ids) => {
            if (await write.submit(() => assignEvaluator(projectId, comparison.id, open.evaluator.id, ids), "Evaluator updated.")) close();
          }}
        />
      )}
      {open?.kind === "remove" && (
        <ConfirmDialog
          title={`Remove ${open.evaluator.evaluator.label}?`} message="The evaluator is removed with anything they entered." confirmLabel="Remove evaluator"
          onCancel={close}
          onConfirm={() => { close(); void write.run(() => removeEvaluator(projectId, comparison.id, open.evaluator.id), "Evaluator removed."); }}
        />
      )}
      {open?.kind === "withdraw" && (
        <CommentConfirmDialog
          title={`Withdraw ${open.evaluator.evaluator.label}?`} intro="Their scores are kept and no longer counted. A reason is required."
          commentLabel="Reason" commentRequired confirmLabel="Withdraw evaluator" onCancel={close}
          onConfirm={async (reason) => {
            close();
            await write.run(() => withdrawEvaluator(projectId, comparison.id, open.evaluator.id, reason), "Evaluator withdrawn.");
          }}
        />
      )}
      {open?.kind === "open" && (
        <OpenScoresDialog
          waiting={waiting.map((e) => e.evaluator.label)} needsReason={active.length === 0 || waiting.length > 0} error={write.error} onClose={close}
          onSave={async (reason) => {
            if (await write.submit(() => openScoring(projectId, comparison.id, comparison.row_version, reason), "Scores opened.")) close();
          }}
        />
      )}
      {open?.kind === "reopen" && (
        <ReopenScoresDialog
          evaluators={active} error={write.error} onClose={close}
          onSave={async (reason, ids) => {
            if (await write.submit(() => reopenScoring(projectId, comparison.id, comparison.row_version, reason, ids), "Scoring reopened.")) close();
          }}
        />
      )}
    </>
  );
}
