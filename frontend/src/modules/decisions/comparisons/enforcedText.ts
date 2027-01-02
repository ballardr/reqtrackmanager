/**
 * Module: modules/decisions/comparisons/enforcedText
 *
 * The words for an evaluation criterion that a comparison type enforces, and the criteria of a template that it enforces.
 *
 * External dependencies: `utils/assessment`.
 */
import { onScale, type AssessmentScale } from "../../../utils/assessment";
import { amount } from "./types";
import type { TemplateCriterion, TypeTemplate } from "./types";

/** Why the fixed settings of a comparison's criterion are unavailable, and who can change them. */
export const enforcedReason = (typeName: string) => (
  `Enforced by the comparison type ${typeName}: the criterion cannot be deleted, and its name, type and mandatory setting are fixed, and the minimum score and scale of a Scale.\n`
  + "A person who can change the template of the type can change them."
);

/** Why a field of a criterion cannot be changed: in a few words under it, and in full in its help. */
export interface FieldLock {
  hint: string;
  reason: string;
}

/** Why a project's template cannot change a criterion of the organisation's. */
export const ORGANISATION_LOCK: FieldLock = {
  hint: "Enforced by the organisation",
  reason: "Enforced by the organisation: the criterion cannot be removed, and its name, type and mandatory setting are fixed, and the minimum score and scale of a Scale.\n"
    + "An organisation administrator can change them.",
};

/** The help of a field, with the reason where it is locked. */
export const withLock = (help: string, lock: FieldLock | undefined) => (lock ? `${help}\n${lock.reason}` : help);

/** The criteria every comparison of the type has. */
export const enforcedCriteria = (template: TypeTemplate | null): TemplateCriterion[] => template?.criteria.filter((c) => c.is_enforced) ?? [];

/**
 * The score at the same place of another scale, as the server calculates it.
 *
 * @param score The score on `from`.
 * @param from / to The scales.
 * @returns For example `5.5` for 3 of 1 to 5 on 1 to 10, with at most three decimal places.
 */
export function onOtherScale(score: string, from: AssessmentScale, to: AssessmentScale): string {
  return from.min === to.min && from.max === to.max ? score : amount(onScale(Number(score), from, to), 3);
}
