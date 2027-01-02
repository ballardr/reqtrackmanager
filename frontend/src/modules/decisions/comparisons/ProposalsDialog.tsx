/**
 * Module: modules/decisions/comparisons/ProposalsDialog
 *
 * The values an AI client proposed and nobody has confirmed, for a person to confirm or discard.
 *
 * Responsibilities: list the shared proposals, or an evaluator's own; confirm or discard one, or all of them.
 *
 * Design decisions:
 * - Every action quotes when the list was read, so a proposal recorded or changed since is left alone.
 * - Discarding deletes proposed values, so discarding all of them asks first. The importance of a criterion cannot be empty; it
 *   is changed on the Weights tab, so it has no Discard.
 *
 * External dependencies: `partsApi`, `DirectoryTable`.
 */
import { Check, Trash2 } from "lucide-react";
import { useMemo, useState } from "react";

import { CellText } from "../../../components/CellText";
import { ConfirmDialog } from "../../../components/ConfirmDialog";
import { DirectoryTable } from "../../../components/DirectoryTable";
import { FilteredRows } from "../../../components/FilteredRows";
import { IconAction } from "../../../components/IconAction";
import { LoadFailed } from "../../../components/LoadFailed";
import { MarkdownSummary } from "../../../components/MarkdownSummary";
import { Modal } from "../../../components/Modal";
import { Notice } from "../../../components/Notice";
import { cycleSort, type SortState } from "../../../components/sortState";
import { Spinner } from "../../../components/Spinner";
import { toErrorMessage, useToast } from "../../../context/ToastContext";
import { useLoadOnChange } from "../../../hooks/useLoadOnChange";
import { PAIRWISE_STRENGTH_LABEL } from "../../../utils/pairwise";
import { sortRows } from "../../../utils/sortRows";
import { mandatoryText, numberScoringText } from "./criterionSettings";
import { valueWords } from "./matrixModel";
import type { Proposal, ProposalsPage } from "./partTypes";
import { confirmProposals, discardProposals, listProposals } from "./partsApi";
import { amount } from "./types";
import { useShownNames } from "./useShownNames";

/** Proposals listed at once; the rest follow as these are settled. */
const SHOWN = 200;
const SEARCH_ABOVE = 10;

/** What a proposal is about. */
function subjectOf(p: Proposal): string {
  if (p.kind === "importance") return `Importance of ${p.criterion_label ?? ""}`;
  if (p.kind === "weight_judgement") return `${p.preferred_label ?? ""} compared with ${p.other_label ?? ""}`;
  if (p.kind === "option_judgement") return `${p.preferred_label ?? ""} compared with ${p.other_label ?? ""} under ${p.criterion_label ?? ""}`;
  return `${p.option_label ?? ""} under ${p.criterion_label ?? ""}`;
}

/** The value proposed, in words. */
function valueOf(p: Proposal): string {
  if (p.strength !== null) return `${PAIRWISE_STRENGTH_LABEL[p.strength]} (${p.strength})`;
  if (p.kind === "score") return valueWords(p, p.unit);
  const rule = p.is_mandatory ? `Mandatory: ${mandatoryText({ is_mandatory: true, minimum_score: p.minimum_score })}` : null;
  const weight = p.importance_rank !== null ? `Place ${p.importance_rank}` : p.weight !== null ? `Weight ${amount(p.weight)}` : null;
  const scoring = p.number_scoring && numberScoringText(p.number_scoring, p.unit);
  return [rule, weight, scoring].filter(Boolean).join("; ") || "–";
}

/**
 * @param projectId / comparisonId The comparison.
 * @param evaluatorId The evaluator whose own proposals are listed; left out for the shared ones.
 * @param editable Whether the person may settle them.
 * @param onChanged Called after proposals were settled.
 * @param onClose Closes the dialog.
 */
export function ProposalsDialog({ projectId, comparisonId, evaluatorId, editable, onChanged, onClose }: {
  projectId: string;
  comparisonId: string;
  evaluatorId?: string;
  editable: boolean;
  onChanged: () => void;
  onClose: () => void;
}) {
  const { showToast } = useToast();
  const names = useShownNames();
  const [read, setPage] = useState<ProposalsPage | null>(null);
  const page = useMemo(() => {
    const shown = (label: string | null) => label && names.show(label);
    return read && {
      ...read,
      items: read.items.map((p) => ({
        ...p, criterion_label: shown(p.criterion_label), option_label: shown(p.option_label), preferred_label: shown(p.preferred_label),
        other_label: shown(p.other_label),
      })),
    };
  }, [read, names]);
  const [failure, setFailure] = useState<string | null>(null);
  const [search, setSearch] = useState("");
  const [sort, setSort] = useState<SortState | null>(null);
  const [busy, setBusy] = useState(false);
  const [asking, setAsking] = useState(false);

  const load = async () => {
    try {
      setPage(await listProposals(projectId, comparisonId, SHOWN, evaluatorId));
      setFailure(null);
    } catch (err) {
      setFailure(toErrorMessage(err, "Could not load the proposed values."));
    }
  };
  useLoadOnChange(load, [projectId, comparisonId, evaluatorId]);

  async function settle(action: "confirm" | "discard", ids: string[] | null) {
    if (!page?.recorded_until) return;
    setBusy(true);
    setAsking(false);
    try {
      const { resolved, notices } = action === "confirm"
        ? await confirmProposals(projectId, comparisonId, page.recorded_until, ids, evaluatorId)
        : await discardProposals(projectId, comparisonId, page.recorded_until, ids, evaluatorId);
      showToast(`${resolved} ${resolved === 1 ? "value" : "values"} ${action === "confirm" ? "confirmed" : "discarded"}.`, "success", { details: notices });
      onChanged();
      await load();
    } catch (err) {
      showToast(toErrorMessage(err, "Could not update the proposed values."), "error");
    } finally {
      setBusy(false);
    }
  }

  const some = editable && page !== null && page.total_count > 0;
  return (
    <Modal title="Values proposed by AI" onClose={onClose} size="lg">
      <div className="stack">
        {failure && <LoadFailed message={failure} onRetry={() => { setFailure(null); void load(); }} />}
        {!failure && page === null && <Spinner />}
        {page !== null && page.total_count > page.items.length && <Notice>The first {page.items.length} of {page.total_count} values are listed.</Notice>}
        {page !== null && (
          <FilteredRows
            sectionKey="proposals" rows={page.items} noun="values" search={search} onSearch={setSearch} searchAbove={SEARCH_ABOVE}
            searchPlaceholder="Search by option, criterion or rationale" searchText={(p) => [subjectOf(p), valueOf(p), p.rationale ?? ""]}
            toolbar={some && (
              <>
                <button type="button" className="btn" disabled={busy} onClick={() => setAsking(true)}>Discard all</button>
                <button type="button" className="btn btn-primary" disabled={busy} onClick={() => void settle("confirm", null)}>Confirm all</button>
              </>
            )}
          >
            {(matching) => (
              <DirectoryTable
                ariaLabel="Values proposed by AI" rowKey={(p) => p.id} sort={sort} onSort={(key) => setSort(cycleSort(sort, key))}
                emptyState={<p className="text-muted">No proposed value is waiting to be confirmed.</p>}
                rows={sortRows(matching, sort, { subject: subjectOf, value: valueOf, rationale: (p) => p.rationale })}
                columns={[
                  { key: "subject", label: "About", sortable: true, render: (p) => <CellText lines={3}>{subjectOf(p)}</CellText> },
                  { key: "value", label: "Proposed value", sortable: true, render: (p) => <CellText lines={3}>{valueOf(p)}</CellText> },
                  {
                    key: "rationale", label: "Rationale", sortable: true,
                    render: (p) => (p.rationale ? <MarkdownSummary text={p.rationale} math lines={3} /> : "–"),
                  },
                  ...(editable ? [{
                    key: "actions", label: "Actions", fixedWidth: "5.5rem",
                    render: (p: Proposal) => (
                      <div className="row" style={{ flexWrap: "nowrap", gap: "var(--space-1)" }}>
                        <IconAction label={`Confirm: ${subjectOf(p)}`} disabled={busy} onClick={() => void settle("confirm", [p.id])}><Check /></IconAction>
                        {p.kind !== "importance" && (
                          <IconAction label={`Discard: ${subjectOf(p)}`} disabled={busy} onClick={() => void settle("discard", [p.id])}><Trash2 /></IconAction>
                        )}
                      </div>
                    ),
                  }] : []),
                ]}
              />
            )}
          </FilteredRows>
        )}
        {asking && (
          <ConfirmDialog
            title="Discard every proposed value?" confirmLabel="Discard all" onCancel={() => setAsking(false)}
            message="The proposed scores and comparisons are deleted. The importance of a criterion is kept." onConfirm={() => void settle("discard", null)}
          />
        )}
      </div>
    </Modal>
  );
}
