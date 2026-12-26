/**
 * Module: modules/traceability/profileTabHelp
 *
 * The `(?)` text of each headed policy part of a governance profile's tabs, saying what the part governs and how it
 * differs from the parts beside it.
 */
export const TAB_HELP = {
  rules: "Which links a record of each type must have. A record that lacks them does not meet the rule.",
  matrices: "Tables of one record type against another, showing which pairs are linked. A matrix reports and does not require.",
  approval: "Who may approve a record of each type.",
  lifecycle: "Which optional states a project must keep, whether steps may be skipped and when a record counts as stale.",
  review: "How often a record of each type is reviewed after approval, and who is reminded.",
  linkReview: "What happens to a link when the record at its other end leaves force.",
} as const;
