/**
 * Module: modules/decisions/comparisons/ComparisonModerationTab
 *
 * The Moderation tab of a comparison scored independently: every cell with the evaluators' scores side by side, and the agreed one.
 *
 * Responsibilities: list all cells, those not agreed or those to discuss; record the agreed score and its rationale, or the agreed
 * pairwise comparison of a criterion scored in pairs.
 *
 * External dependencies: `ModerationCellDialog`, `partsApi`.
 */
import { useMemo, useState } from "react";

import { Badge } from "../../../components/Badge";
import { CellText } from "../../../components/CellText";
import { DetailCard } from "../../../components/DetailCard";
import { DirectoryTable } from "../../../components/DirectoryTable";
import { FilteredRows } from "../../../components/FilteredRows";
import { LoadFailed } from "../../../components/LoadFailed";
import { cycleSort, type SortState } from "../../../components/sortState";
import { Spinner } from "../../../components/Spinner";
import { toErrorMessage } from "../../../context/ToastContext";
import { useLoadOnChange } from "../../../hooks/useLoadOnChange";
import { labelOptions } from "../../../utils/labelOptions";
import { sortRows } from "../../../utils/sortRows";
import { optionQuestion } from "./cellView";
import { COMPARISONS_HELP } from "./help";
import { JudgementsDialog } from "./JudgementsDialog";
import { ModerationCellDialog } from "./ModerationCellDialog";
import { agreedValue, evaluatorValueText, spreadText } from "./partText";
import { MODERATION_SHOW_LABEL } from "./partTypes";
import type { Evaluators, ModerationCell, ModerationPage, ModerationShow, ScoreGrid } from "./partTypes";
import { getModeration, getOptionJudgements, saveOptionJudgements, saveScores } from "./partsApi";
import type { Comparison, Criteria, Criterion } from "./types";
import { usePartsWrite } from "./usePartsWrite";
import { useShownNames } from "./useShownNames";

/** Cells read at once, and the most one request reads. */
const PAGE = 100;
const MAX_PAGE = 500;

const agreedText = (cell: ModerationCell) => (
  cell.is_agreed ? evaluatorValueText(agreedValue(cell), cell.unit) : cell.needs_agreement ? "Not agreed" : "Not needed"
);

/**
 * @param projectId The comparison's project.
 * @param comparison / criteria / evaluators The comparison.
 * @param grid The options in order, for the pairwise comparison.
 * @param onChanged Called after an agreed value was recorded.
 */
export function ComparisonModerationTab({ projectId, comparison, criteria, evaluators, grid, onChanged }: {
  projectId: string;
  comparison: Comparison;
  criteria: Criteria;
  evaluators: Evaluators;
  grid: ScoreGrid | null;
  onChanged: () => void;
}) {
  const write = usePartsWrite(onChanged);
  const [show, setShow] = useState<ModerationShow | "">("");
  const shownNames = useShownNames();
  const [read, setPage] = useState<ModerationPage | null>(null);
  const page = useMemo(() => read && {
    ...read,
    items: read.items.map((cell) => ({
      ...cell, option_label: shownNames.show(cell.option_label), criterion_label: shownNames.show(cell.criterion_label),
    })),
  }, [read, shownNames]);
  const [failure, setFailure] = useState<string | null>(null);
  const [search, setSearch] = useState("");
  const [sort, setSort] = useState<SortState | null>(null);
  const [opened, setOpened] = useState<ModerationCell | null>(null);
  const [pairs, setPairs] = useState<Criterion | null>(null);
  const sealed = evaluators.scoring_stage === "scoring";
  const editable = evaluators.may_moderate && !comparison.is_locked;
  const names = new Map(evaluators.items.map((e) => [e.id, e.evaluator.label]));
  const nameOf = (id: string) => names.get(id) ?? "a removed evaluator";

  const load = async () => {
    if (sealed) return;
    try {
      // What was listed already is read again in one request, so a saved value does not shorten the list.
      setPage(await getModeration(projectId, comparison.id, show || "all", 0, Math.min(MAX_PAGE, Math.max(PAGE, page?.items.length ?? 0))));
      setFailure(null);
    } catch (err) {
      setFailure(toErrorMessage(err, "Could not load the evaluators' scores."));
    }
  };
  useLoadOnChange(load, [projectId, comparison.id, comparison.row_version, show, sealed]);

  async function loadMore() {
    if (!page) return;
    try {
      const more = await getModeration(projectId, comparison.id, show || "all", page.items.length, PAGE);
      setPage({ ...more, items: [...page.items, ...more.items] });
    } catch (err) {
      setFailure(toErrorMessage(err, "Could not load the evaluators' scores."));
    }
  }

  if (sealed) {
    return (
      <DetailCard heading="Moderation" help={COMPARISONS_HELP.moderation}>
        <p className="text-muted">The evaluators' scores are sealed. A moderator opens them on the Evaluators tab.</p>
      </DetailCard>
    );
  }
  const close = () => { setOpened(null); setPairs(null); write.clear(); };
  const inPairs = (criterionId: string) => criteria.items.find((c) => c.id === criterionId && c.score_method === "pairwise");

  return (
    <DetailCard heading="Moderation" help={COMPARISONS_HELP.moderation}>
      {failure && <LoadFailed message={failure} onRetry={() => { setFailure(null); void load(); }} />}
      {!failure && !page && <Spinner />}
      {page && (
        <FilteredRows
          sectionKey="comparison-moderation" rows={page.items} noun="scores" search={search} onSearch={setSearch}
          searchPlaceholder="Search by option or criterion" searchText={(cell) => [cell.option_label, cell.criterion_label]} searchAbove={-1}
          choices={[{
            key: "show", label: "Show", allLabel: MODERATION_SHOW_LABEL.all, value: show, onChange: setShow,
            options: labelOptions(MODERATION_SHOW_LABEL).filter((option) => option.value !== "all"),
            // The server filters, so every row it returned matches the choice.
            of: () => show,
          }]}
        >
          {(matching) => (
            <DirectoryTable
              ariaLabel="Scores to agree" rowKey={(cell) => `${cell.option_id}:${cell.criterion_id}`} sort={sort} onSort={(key) => setSort(cycleSort(sort, key))}
              emptyState={<p className="text-muted">{show === "" ? "There is nothing to agree yet." : "No score matches this choice."}</p>}
              onRowClick={setOpened} total={search ? undefined : page.total_count} onLoadMore={search ? undefined : () => void loadMore()}
              rows={sortRows(matching, sort, {
                option: (cell) => cell.option_label, criterion: (cell) => cell.criterion_label, scores: (cell) => (cell.spread === null ? null : Number(cell.spread)),
                agreed: agreedText,
              })}
              columns={[
                { key: "option", label: "Option", sortable: true, render: (cell) => <CellText lines={2}>{cell.option_label}</CellText> },
                { key: "criterion", label: "Criterion", sortable: true, render: (cell) => <CellText lines={2}>{cell.criterion_label}</CellText> },
                {
                  key: "scores", label: "Evaluators' values", sortable: true,
                  render: (cell) => (
                    <>
                      {page.shows_individual && <CellText lines={2}>{cell.values.filter((v) => v.is_counted).map((v) => evaluatorValueText(v, cell.unit)).join(" · ") || "–"}</CellText>}
                      {spreadText(cell) && <CellText lines={2} className="text-muted">{spreadText(cell)!}</CellText>}
                      {cell.is_marked && <Badge tone="warning">To discuss</Badge>}
                    </>
                  ),
                },
                { key: "agreed", label: "Agreed", sortable: true, render: (cell) => <CellText lines={2}>{agreedText(cell)}</CellText> },
              ]}
            />
          )}
        </FilteredRows>
      )}
      {opened && !pairs && (
        <ModerationCellDialog
          projectId={projectId} cell={opened} nameOf={nameOf} showsIndividual={page?.shows_individual ?? false} editable={editable} error={write.error}
          scale={{ min: comparison.scale_min, max: comparison.scale_max }} onClose={close}
          onCompare={inPairs(opened.criterion_id) && (() => setPairs(inPairs(opened.criterion_id)!))}
          onSave={async (entry) => { if (await write.submit(() => saveScores(projectId, comparison.id, [entry]), "Value agreed.")) close(); }}
        />
      )}
      {pairs && grid && (
        <JudgementsDialog
          title={`Agreed comparison of options: ${pairs.label}`} question={optionQuestion(pairs)} editable={editable} error={write.error} onClose={close}
          items={grid.option_ids.map((id, index) => ({ key: id, label: grid.option_labels[index] }))}
          read={() => getOptionJudgements(projectId, comparison.id, pairs.id)}
          onSave={async (change) => {
            if (await write.submit(() => saveOptionJudgements(projectId, comparison.id, pairs.id, change), "Comparisons saved.")) close();
          }}
        />
      )}
    </DetailCard>
  );
}
