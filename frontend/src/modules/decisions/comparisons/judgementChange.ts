/**
 * Module: modules/decisions/comparisons/judgementChange
 *
 * What a save of pairwise answers sends: the answers given since they were read, and the pairs whose answer was removed.
 *
 * Design decisions: an answer that was given again, even the same one, is sent, because it confirms a proposal and a marked
 * answer. An untouched one is not, so a save never claims somebody else's answer.
 *
 * External dependencies: none.
 */
import type { PairwiseJudgement } from "../../../utils/pairwise";
import type { Judgement, JudgementsChange } from "./partTypes";

const pairOf = (a: string, b: string) => [a, b].sort().join(":");

/** An answer as the pairwise screen holds it, with the stored one it stands for while it is untouched. */
export interface HeldJudgement extends PairwiseJudgement {
  stored?: Judgement;
}

/** Stored answers as the pairwise screen holds them. */
export const heldFrom = (judgements: readonly Judgement[]): HeldJudgement[] => (
  judgements.map((stored) => ({ preferred: stored.preferred_id, other: stored.other_id, strength: stored.strength, stored }))
);

/**
 * @param before The stored answers.
 * @param now The answers held, where one that was given since carries no `stored`.
 * @param reason The reason given for the new answers; empty keeps what the pair had.
 * @returns The change to send.
 */
export function judgementChange(before: readonly Judgement[], now: readonly HeldJudgement[], reason = ""): JudgementsChange {
  const earlier = new Map(before.map((j) => [pairOf(j.preferred_id, j.other_id), j]));
  const kept = new Set(now.map((j) => pairOf(j.preferred, j.other)));
  return {
    judgements: now.filter((j) => !j.stored).map((j) => ({
      preferred_id: j.preferred, other_id: j.other, strength: j.strength,
      rationale: reason || (earlier.get(pairOf(j.preferred, j.other))?.rationale ?? null),
    })),
    remove: before.filter((j) => !kept.has(pairOf(j.preferred_id, j.other_id))).map((j) => ({ first_id: j.preferred_id, second_id: j.other_id })),
  };
}
