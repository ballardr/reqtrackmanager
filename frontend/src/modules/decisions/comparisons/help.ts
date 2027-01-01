/**
 * Module: modules/decisions/comparisons/help
 *
 * The `(?)` field help of the options comparison screens (docs/ux-style-guide.md, "Pattern: field help"): what a field is,
 * what it affects and, where it helps, a typical value.
 */

/** Help text passed as `help` to the shared field components. */
export const COMPARISONS_HELP = {
  question: "What has to be chosen, and for whom, in Markdown.",
  type: "The kind of comparison, chosen from the types defined for the project. A type can have a template with evaluation criteria and scoring settings.",
  template: "Copies the evaluation criteria and scoring settings of the type's template into the new comparison. Later changes to the template do not change it.",
  owner: "The person or group accountable for the comparison. They can edit, start, conclude and reopen it.",
  moderator: "The person or group who opens the scores of independent evaluators and records the agreed ones. Without one, the owner moderates.",
  dueDate: "The date by which the comparison should be concluded. One still being worked on after it is marked overdue.",
  summary: "The result in words, in Markdown: what separates the options and what is uncertain.",
  recommendation: "What is recommended and under which conditions, in Markdown.",
  recommendedOptions: "The options the comparison recommends: none, one or several. Where they are not the highest ranked, a reason is required.",
  recommendationReason: "Why the recommended options are not the highest ranked, in Markdown. It is kept with this conclusion.",
  decisionType: "The type of the Decision to create. Its text starts with the question, the options and the reasons of this comparison.",
  result: "Each option's total is the average of its scores by the weights of the criteria. An option that fails a mandatory criterion is ruled out.",
  criteria: "What the options are judged by. A mandatory criterion is passed or failed; a weighted one counts by its share of the total weight.",
  supporting: "The comparisons linked to this Decision and what each recommends. Approving a comparison does not change the Decision.",
  versions: "What each conclusion said, kept unchanged when the comparison is returned or reopened.",
  typesOrganization: "The comparison types every project of this organisation sees by default, each with an optional template. A project may rename, reorder, disable, hide or add types, or use a template of its own.",
  typesProject: "The comparison types offered in this project: the organisation's with this project's own changes, and any added for this project only. A comparison that uses a hidden or disabled type keeps it.",
  templateColumn: "The evaluation criteria and scoring settings that a new comparison of the type starts with.",
  templateUse: "Whether this project uses the organisation's template for the type, a template of its own, or none.",
  scale: "The lowest and highest score an option can be given under a weighted criterion, such as 1 and 5.",
  weightingMethod: "Where the weights come from: entered as numbers, derived from an order of importance, or derived from comparing the criteria in pairs.",
  scoringMode: "Agreed scores are entered together. Independent evaluators each score separately, and the scores stay sealed until a moderator opens them.",
  spreadThreshold: "The difference between evaluators' scores, in points of the scale, from which a score is marked for discussion.",
  criterionKind: "A mandatory criterion is passed or failed and rules an option out. A weighted criterion adds to the total.",
  scoreMethod: "How the options are scored under this criterion: each on the scale, or against each other in pairs.",
  weight: "The importance of the criterion relative to the others, such as 3. Leave it empty to start with an equal weight.",
  rank: "The place in the order of importance, 1 for the most important. Leave it empty to decide it in the comparison.",
  lowestMeaning: "What the lowest score stands for, so that everyone scores alike.",
  highestMeaning: "What the highest score stands for, so that everyone scores alike.",
  concludedCounts: "Whether a concluded comparison is enough where a rule or an approver looks for an approved record, or only an approved one.",
  settingsOrganization: "What the projects of this organisation follow until a project or its parent project makes a choice of its own.",
  moderationBy: "Who can open the scores of independent evaluators and record the agreed ones.",
} as const;
