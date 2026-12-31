/**
 * Module: components/PairwiseQuestion
 *
 * One question of a pairwise comparison: which of two items matters more, and by how much. The answer is given on the
 * nine-point scale in words and handed over on "Record answer".
 *
 * Design: the caller keys it by the pair, so each question starts empty (or from the answer being edited) and no earlier
 * choice suggests the next one. Nothing on it says what the other answers imply, for the same reason. The labels are
 * radio options, which wrap, so a long name does not change the layout.
 *
 * Dependencies: `RadioGroupField`, `LabeledSelect`, `utils/pairwise` for the scale.
 */
import { useEffect, useRef, useState } from "react";

import { useStrings } from "../context/TerminologyContext";
import { PAIRWISE_STRENGTH_LABEL, type PairwiseJudgement } from "../utils/pairwise";
import { LabeledSelect } from "./LabeledSelect";
import { RadioGroupField } from "./RadioGroupField";

/** An item that is compared: its key in the judgements and what a person reads. */
export interface PairwiseItem {
  key: string;
  label: string;
}

type Side = "first" | "second" | "equal";

/** The choice that a stored answer stands for. */
function sideOf(first: PairwiseItem, answer?: PairwiseJudgement): Side | "" {
  if (!answer) return "";
  if (answer.strength === 1) return "equal";
  return answer.preferred === first.key ? "first" : "second";
}

/**
 * @param first One item of the pair.
 * @param second The other item.
 * @param question The question asked.
 * @param answer The answer already recorded for the pair, when it is edited.
 * @param takeFocus Whether to move the focus to the question when it appears (it follows an answer or an Edit button).
 * @param onAnswer Receives the judgement.
 */
export function PairwiseQuestion({
  first, second, question, answer, takeFocus = false, onAnswer,
}: {
  first: PairwiseItem;
  second: PairwiseItem;
  question: string;
  answer?: PairwiseJudgement;
  takeFocus?: boolean;
  onAnswer: (judgement: PairwiseJudgement) => void;
}) {
  const strings = useStrings();
  const [side, setSide] = useState<Side | "">(sideOf(first, answer));
  const [strength, setStrength] = useState(answer && answer.strength > 1 ? String(answer.strength) : "");
  const box = useRef<HTMLDivElement>(null);
  const focusOnMount = useRef(takeFocus);
  useEffect(() => {
    if (focusOnMount.current) box.current?.querySelector<HTMLInputElement>("input[type=radio]:checked, input[type=radio]")?.focus();
  }, []);

  const directed = side === "first" || side === "second";
  const complete = side === "equal" || (directed && strength !== "");
  function record() {
    const [preferred, other] = side === "second" ? [second, first] : [first, second];
    onAnswer({ preferred: preferred.key, other: other.key, strength: side === "equal" ? 1 : Number(strength) });
  }

  return (
    <div ref={box} className="stack">
      <RadioGroupField<Side | "">
        label={question} value={side} helpNotNeeded onChange={setSide}
        options={[
          { value: "first", label: first.label }, { value: "second", label: second.label }, { value: "equal", label: strings.pairwise.both },
        ]}
      />
      {directed && (
        <LabeledSelect
          label={strings.pairwise.strength} help={strings.help.pairwiseStrength} value={strength} onChange={setStrength} fixedWidth="20rem"
          options={Object.entries(PAIRWISE_STRENGTH_LABEL).filter(([value]) => value !== "1")
            .map(([value, words]) => ({ value, label: strings.pairwise.strengthOption(words, Number(value)) }))}
        />
      )}
      <div className="row">
        <button type="button" className="btn btn-sm" disabled={!complete} onClick={record}>{strings.pairwise.record}</button>
      </div>
    </div>
  );
}
