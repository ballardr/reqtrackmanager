/**
 * Module: components/PairwiseJudgements
 *
 * Pairwise comparison of a set of items (the Analytic Hierarchy Process), for any screen that turns "which of these two
 * matters more" into weights: the next question, the result with how certain it is, and every answer, each of which can
 * be changed or removed.
 *
 * Responsibilities:
 * - Ask the most useful pair, or one the person chooses.
 * - Show the percentages as soon as the answers connect every item, with the neighbours whose order could still change.
 * - Name the items not connected yet and the answers that disagree with the rest. Neither blocks anything here.
 *
 * Design decisions:
 * - Controlled: the caller holds the judgements and stores them; everything shown is calculated in the browser
 *   (`utils/pairwise`), so an answer shows its effect at once. The server calculates the stored result itself.
 * - The judgements must name only the items given; a caller whose items can change passes the ones that still apply.
 *
 * Dependencies: `PairwiseQuestion`, `DirectoryTable`, `FilteredRows`, `Notice`, `HeadedSection`.
 */
import { Pencil, Trash2 } from "lucide-react";
import { useRef, useState } from "react";

import { useStrings } from "../context/TerminologyContext";
import {
  evaluatePairwise, PAIRWISE_STRENGTH_LABEL, toPercentages, type PairwiseJudgement,
} from "../utils/pairwise";
import { sortRows } from "../utils/sortRows";
import { CellText } from "./CellText";
import { DirectoryTable } from "./DirectoryTable";
import { FieldHelp } from "./FieldHelp";
import { FilteredRows } from "./FilteredRows";
import { FormGrid } from "./FormGrid";
import { HeadedSection } from "./HeadedSection";
import { IconAction } from "./IconAction";
import { LabeledSelect } from "./LabeledSelect";
import { Notice } from "./Notice";
import { PairwiseQuestion, type PairwiseItem } from "./PairwiseQuestion";
import { cycleSort, type SortState } from "./sortState";

/** Answers beyond this many are given a search. */
const SEARCH_ABOVE = 10;

const samePair = (a: PairwiseJudgement, first: string, second: string) => (
  (a.preferred === first && a.other === second) || (a.preferred === second && a.other === first)
);

/** A ratio as people read it: one decimal place, and two below 1 so that a small one is not shown as 0. */
const ratioText = (ratio: number) => (ratio < 1 ? ratio.toFixed(2) : ratio.toFixed(1));

/**
 * @param items The items compared, at least one, in the order they are listed.
 * @param judgements The answers so far, at most one per pair, naming only `items`.
 * @param onChange Receives the whole new set after each answer, change or removal.
 * @param question The question asked of each pair (default "Which matters more?").
 */
export function PairwiseJudgements({
  items, judgements, onChange, question,
}: {
  items: PairwiseItem[];
  judgements: PairwiseJudgement[];
  onChange: (judgements: PairwiseJudgement[]) => void;
  question?: string;
}) {
  const strings = useStrings();
  const text = strings.pairwise;
  const [chosen, setChosen] = useState<[string, string] | null>(null);
  const [moveFocus, setMoveFocus] = useState(false);
  const [search, setSearch] = useState("");
  const [answerSort, setAnswerSort] = useState<SortState | null>(null);
  const [resultSort, setResultSort] = useState<SortState | null>(null);
  const status = useRef<HTMLParagraphElement>(null);

  const byKey = new Map(items.map((item) => [item.key, item]));
  const name = (key: string) => byKey.get(key)?.label ?? key;
  const result = evaluatePairwise(items.map((item) => item.key), judgements);
  const percentages = result.weights ? toPercentages(result.weights) : null;
  const weights = result.weights;
  const open = new Set(result.close.flat());

  // A chosen pair can name an item that has since been left out; the suggestion then takes its place.
  const own = chosen && chosen[0] !== chosen[1] && chosen.every((key) => byKey.has(key)) ? chosen : null;
  const suggested = result.nextQuestion;
  const pair: [string, string] | null = own ?? (suggested ? [suggested.first, suggested.second] : null);
  const first = pair ? byKey.get(pair[0]) : undefined;
  const second = pair ? byKey.get(pair[1]) : undefined;
  const recorded = first && second ? judgements.find((j) => samePair(j, first.key, second.key)) : undefined;

  function answer(judgement: PairwiseJudgement) {
    const next = judgements.some((j) => samePair(j, judgement.preferred, judgement.other))
      ? judgements.map((j) => (samePair(j, judgement.preferred, judgement.other) ? judgement : j))
      : [...judgements, judgement];
    setChosen(null);
    setMoveFocus(true);
    onChange(next);
    // With no question left to take the focus, it goes to the status line instead of being lost with the button.
    if (evaluatePairwise(items.map((item) => item.key), next).nextQuestion === null) status.current?.focus();
  }
  function choose(next: [string, string] | null, focus: boolean) {
    setMoveFocus(focus);
    setChosen(next);
  }

  const implied = (preferred: string, other: string) => (weights ? weights[preferred] / weights[other] : null);
  const impliedText = (preferred: string, other: string, ratio: number) => {
    if (Math.abs(ratio - 1) < 0.05) return text.impliedEqual;
    return ratio > 1 ? text.impliedFor(ratioText(ratio), name(preferred)) : text.impliedFor(ratioText(1 / ratio), name(other));
  };
  const itemOptions = items.map((item) => ({ value: item.key, label: item.label }));
  const complete = result.judged === result.total;

  return (
    <HeadedSection level={4} title={text.title} help={strings.help.pairwise}>
      <p ref={status} role="status" tabIndex={-1} className="text-muted" style={{ margin: 0 }}>
        {weights && !complete ? text.estimated(result.judged, result.total) : text.progress(result.judged, result.total)}
        {weights && !complete && ` ${result.settled ? text.settled : text.notSettled}`}
        {complete && result.total > 0 && ` ${text.allCompared}`}
      </p>
      {result.consistencyRatio !== null && (
        <div className="row" style={{ gap: "var(--space-1)" }}>
          <span>{text.consistency(result.consistencyRatio.toFixed(2))}</span>
          <FieldHelp label={text.consistencyLabel} help={strings.help.pairwiseConsistency} />
        </div>
      )}
      {!weights && result.judged > 0 && (
        <Notice title={text.missingTitle}>{text.missing(result.missing.map(name).join(", "))}</Notice>
      )}
      {result.conflicts.length > 0 && (
        <Notice tone="warning" title={text.conflictsTitle}>
          {text.conflictsIntro}
          <ul style={{ margin: 0 }}>
            {result.conflicts.map(({ judgement: j, implied: ratio }) => (
              <li key={`${j.preferred}:${j.other}`} style={{ overflowWrap: "anywhere" }}>
                {text.conflict(name(j.preferred), name(j.other), j.strength, impliedText(j.preferred, j.other, ratio))}
              </li>
            ))}
          </ul>
        </Notice>
      )}

      {own && (
        <FormGrid minColumn="14rem">
          <LabeledSelect
            label={text.firstItem} helpNotNeeded placeholder={null} value={own[0]} options={itemOptions.filter((o) => o.value !== own[1])}
            onChange={(key) => choose([key, own[1]], false)}
          />
          <LabeledSelect
            label={text.secondItem} helpNotNeeded placeholder={null} value={own[1]} options={itemOptions.filter((o) => o.value !== own[0])}
            onChange={(key) => choose([own[0], key], false)}
          />
        </FormGrid>
      )}
      {first && second && (
        <PairwiseQuestion
          key={`${first.key}:${second.key}`} first={first} second={second} question={question ?? text.question}
          answer={recorded} takeFocus={moveFocus} onAnswer={answer}
        />
      )}
      {items.length > 2 && (
        <div className="row">
          {own
            ? <button type="button" className="btn btn-sm" onClick={() => choose(null, false)}>{text.useSuggested}</button>
            : (
              <button type="button" className="btn btn-sm" onClick={() => choose(pair ?? [items[0].key, items[1].key], false)}>
                {text.chooseOther}
              </button>
            )}
        </div>
      )}

      {weights && percentages && (
        // filter-not-needed: every item is part of one ranking, which a search would break up
        <DirectoryTable
          ariaLabel={text.results} emptyState={null} rowKey={(key) => key} sort={resultSort} onSort={(key) => setResultSort(cycleSort(resultSort, key))}
          rows={sortRows(result.order, resultSort, {
            name, share: (key) => weights[key], order: (key) => (open.has(key) ? text.orderOpen : text.orderSettled),
          })}
          columns={[
            { key: "name", label: text.item, sortable: true, render: (key) => <CellText lines={2}>{name(key)}</CellText> },
            { key: "share", label: text.share, sortable: true, render: (key) => `${percentages[key]}%` },
            {
              key: "order", label: text.order, help: strings.help.pairwiseOrder, sortable: true,
              render: (key) => (open.has(key) ? text.orderOpen : text.orderSettled),
            },
          ]}
        />
      )}
      {judgements.length > 0 && (
        <FilteredRows
          sectionKey="pairwise-answers" rows={judgements} noun={text.noun} search={search} onSearch={setSearch} searchAbove={SEARCH_ABOVE}
          searchPlaceholder={text.search} searchText={(j) => [name(j.preferred), name(j.other)]}
        >
          {(matching) => (
            <DirectoryTable
              ariaLabel={text.answers} emptyState={null} rowKey={(j) => `${j.preferred}:${j.other}`} sort={answerSort}
              onSort={(key) => setAnswerSort(cycleSort(answerSort, key))}
              rows={sortRows(matching, answerSort, {
                name: (j) => name(j.preferred), other: (j) => name(j.other), answer: (j) => j.strength,
                together: (j) => implied(j.preferred, j.other),
              })}
              columns={[
                { key: "name", label: text.preferred, sortable: true, render: (j) => <CellText lines={2}>{name(j.preferred)}</CellText> },
                { key: "other", label: text.other, sortable: true, render: (j) => <CellText lines={2}>{name(j.other)}</CellText> },
                {
                  key: "answer", label: text.answer, sortable: true,
                  render: (j) => text.strengthOption(PAIRWISE_STRENGTH_LABEL[j.strength], j.strength),
                },
                {
                  key: "together", label: text.together, help: strings.help.pairwiseTogether, sortable: true,
                  render: (j) => {
                    const ratio = implied(j.preferred, j.other);
                    return ratio === null ? "–" : ratioText(ratio);
                  },
                },
                {
                  key: "actions", label: strings.common.actionsColumn, fixedWidth: "5.5rem",
                  render: (j) => (
                    <div className="row" style={{ flexWrap: "nowrap", gap: "var(--space-1)" }}>
                      <IconAction label={text.edit(name(j.preferred), name(j.other))} onClick={() => choose([j.preferred, j.other], true)}><Pencil /></IconAction>
                      <IconAction
                        label={text.remove(name(j.preferred), name(j.other))}
                        onClick={() => { onChange(judgements.filter((kept) => kept !== j)); status.current?.focus(); }}
                      ><Trash2 /></IconAction>
                    </div>
                  ),
                },
              ]}
            />
          )}
        </FilteredRows>
      )}
    </HeadedSection>
  );
}
