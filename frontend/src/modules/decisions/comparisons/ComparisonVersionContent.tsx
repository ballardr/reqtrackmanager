/**
 * Module: modules/decisions/comparisons/ComparisonVersionContent
 *
 * The criteria, weights and matrix of one version of a comparison, for reading: each score with its rationale and evidence, the
 * evaluators' scores it was agreed from, and the pairwise comparisons it was calculated from.
 *
 * Design decisions: every option is read before the matrix is drawn, because a version never changes and its page is read whole.
 *
 * External dependencies: `AssessmentMatrix`, `partsApi`.
 */
import { useMemo, useState } from "react";

import { DetailCard } from "../../../components/DetailCard";
import { LoadFailed } from "../../../components/LoadFailed";
import { Spinner } from "../../../components/Spinner";
import { toErrorMessage } from "../../../context/ToastContext";
import { useLoadOnChange } from "../../../hooks/useLoadOnChange";
import { AssessmentMatrix } from "./AssessmentMatrix";
import { CellDialog } from "./CellDialog";
import { cellView, criterionLine, emptyCell, optionQuestion } from "./cellView";
import { CriteriaTable } from "./CriteriaTable";
import { CriterionDialog } from "./CriterionDialog";
import { scaleOf } from "./criterionSettings";
import { COMPARISONS_HELP } from "./help";
import { JudgementsDialog } from "./JudgementsDialog";
import { resultLine, cellText } from "./matrixModel";
import { ModerationCellDialog } from "./ModerationCellDialog";
import { OptionDialog } from "./OptionDialog";
import type { VersionOption } from "./partTypes";
import { getVersionJudgements, listVersionOptions } from "./partsApi";
import { TurnMatrixButton } from "./TurnMatrixButton";
import type { ComparisonVersion, Criterion } from "./types";
import { useMatrixOrientation } from "./useMatrixOrientation";
import { useShownNames } from "./useShownNames";

const PAGE = 200;

type Open = { kind: "cell"; optionId: string; criterionId: string } | { kind: "option"; optionId: string }
  | { kind: "criterion"; criterion: Criterion } | { kind: "pairs"; criterion: Criterion | null };

/**
 * @param projectId / comparisonId The comparison.
 * @param version The version, its names as they are shown.
 */
export function ComparisonVersionContent({ projectId, comparisonId, version }: { projectId: string; comparisonId: string; version: ComparisonVersion }) {
  const names = useShownNames();
  const [read, setOptions] = useState<VersionOption[] | null>(null);
  const options = useMemo(() => read && read.map((option) => ({
    ...option, label: names.show(option.label),
    moderation: option.moderation.map((cell) => ({
      ...cell, option_label: names.show(cell.option_label), criterion_label: names.show(cell.criterion_label),
    })),
  })), [read, names]);
  const [failure, setFailure] = useState<string | null>(null);
  const [open, setOpen] = useState<Open | null>(null);
  const [turned, turn] = useMatrixOrientation(version.option_count);
  const load = async () => {
    try {
      const all: VersionOption[] = [];
      for (;;) {
        const { items, total_count: total } = await listVersionOptions(projectId, comparisonId, version.version_number, all.length, PAGE);
        all.push(...items);
        if (items.length === 0 || all.length >= total) break;
      }
      setOptions(all);
      setFailure(null);
    } catch (err) {
      setFailure(toErrorMessage(err, "Could not load the options of this version."));
    }
  };
  useLoadOnChange(load, [projectId, comparisonId, version.version_number]);

  const scale = { min: version.scale_min, max: version.scale_max };
  const criterionOf = new Map(version.criteria.items.map((c) => [c.id, c]));
  const optionOf = new Map((options ?? []).map((o) => [o.id, o]));
  const evaluatorNames = new Map(version.evaluators.map((e) => [e.id, e.evaluator.label]));
  const close = () => setOpen(null);
  const cellOf = (optionId: string, criterionId: string) => optionOf.get(optionId)?.cells.find((c) => c.criterion_id === criterionId);
  const openedOption = open?.kind === "cell" || open?.kind === "option" ? optionOf.get(open.optionId) : undefined;
  const openedCriterion = open?.kind === "cell" ? criterionOf.get(open.criterionId) : undefined;
  const moderation = open?.kind === "cell" ? openedOption?.moderation.find((m) => m.criterion_id === open.criterionId) : undefined;

  return (
    <>
      <DetailCard
        heading="Evaluation criteria" help={COMPARISONS_HELP.criteria}
        action={version.weighting_method === "pairwise" && (
          <button type="button" className="btn btn-sm" onClick={() => setOpen({ kind: "pairs", criterion: null })}>Show comparisons</button>
        )}
      >
        <CriteriaTable criteria={version.criteria.items} onOpen={(criterion) => setOpen({ kind: "criterion", criterion })} />
      </DetailCard>
      <DetailCard heading="Evaluation matrix" help={COMPARISONS_HELP.turnMatrix} action={<TurnMatrixButton turned={turned} onTurn={turn} />}>
        {failure && <LoadFailed message={failure} onRetry={() => { setFailure(null); void load(); }} />}
        {!failure && options === null && <Spinner />}
        {options !== null && (
          <AssessmentMatrix
            label="Evaluation matrix" turned={turned}
            options={options.map((o) => ({
              id: o.id, name: o.label, line: o.result?.state === "ruled_out" ? "" : resultLine(o.result ?? undefined, scale),
              isRuledOut: o.result?.state === "ruled_out", isRecommended: o.is_recommended,
            }))}
            criteria={version.criteria.items.map((c) => ({
              id: c.id, name: c.label, line: criterionLine(c),
              actions: c.score_method === "pairwise"
                ? [{ label: "Show comparisons", onSelect: () => setOpen({ kind: "pairs", criterion: c }) }] : undefined,
            }))}
            cell={(optionId, criterionId) => {
              const cell = cellOf(optionId, criterionId);
              const criterion = criterionOf.get(criterionId)!;
              return cellView(criterion, cell ? cellText(cell) : "", cell, undefined, false, scaleOf(criterion, scale));
            }}
            onOpenCell={(optionId, criterionId) => setOpen({ kind: "cell", optionId, criterionId })}
            onOpenOption={(optionId) => setOpen({ kind: "option", optionId })}
            onOpenCriterion={(id) => setOpen({ kind: "criterion", criterion: criterionOf.get(id)! })}
          />
        )}
      </DetailCard>

      {open?.kind === "cell" && openedOption && openedCriterion && (moderation ? (
        <ModerationCellDialog
          projectId={projectId} cell={moderation} nameOf={(id) => evaluatorNames.get(id) ?? "a removed evaluator"}
          showsIndividual={version.shows_individual} editable={false} onSave={close} onClose={close}
        />
      ) : (
        <CellDialog
          projectId={projectId} comparisonId={comparisonId} option={{ id: openedOption.id, label: openedOption.label }} criterion={openedCriterion}
          cell={cellOf(openedOption.id, openedCriterion.id) ?? emptyCell(openedCriterion.id)} scale={scaleOf(openedCriterion, scale)} editable={false} onSave={close} onClose={close}
        />
      ))}
      {open?.kind === "option" && openedOption && (
        <OptionDialog projectId={projectId} comparisonId={comparisonId} option={openedOption} scale={scale} editable={false} filesShown={false} onSave={close} onClose={close} />
      )}
      {open?.kind === "criterion" && (
        <CriterionDialog
          projectId={projectId} comparisonId={comparisonId} criterion={open.criterion} scale={scale} isIndependent={version.scoring_mode === "independent"}
          editable={false} onSave={close} onClose={close}
        />
      )}
      {open?.kind === "pairs" && (
        <JudgementsDialog
          title={open.criterion ? `Comparison of options: ${open.criterion.label}` : "Comparison of the criteria"} editable={false} onSave={close} onClose={close}
          question={open.criterion ? optionQuestion(open.criterion) : "Which criterion matters more?"}
          items={open.criterion
            ? version.ranking.options.map((o) => ({ key: o.option_id, label: o.label }))
            : version.criteria.items.map((c) => ({ key: c.id, label: c.label }))}
          read={() => getVersionJudgements(projectId, comparisonId, version.version_number, open.criterion?.id ?? null)}
        />
      )}
    </>
  );
}
