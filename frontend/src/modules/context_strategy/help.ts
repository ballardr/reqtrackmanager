/**
 * Module: context_strategy/help
 *
 * The `(?)` field help for this module's own fields (docs/ux-style-guide.md, "Pattern: field help").
 * It lives in the module, not in the core string table, so a module's copy never needs a core edit.
 * One or two sentences per field: what it is, what it affects, a typical value.
 */

/** Help text for the Context & Strategy module's form fields, passed as `help` to the shared field components. */
export const CONTEXT_STRATEGY_HELP = {
  painPointType: "The kind of Pain Point, which sets how it is grouped and reported. Types are defined in the project or organisation settings.",
  scoringPersonaOverride:
    "General holds one level for each criterion. Add a persona only where its levels differ from General: it overrides the criteria scored per persona (such as Severity) and takes General's level for the rest.\nCriteria scored for the whole Pain Point (such as Job size) are set under General only.\nWith personas added, the roll-up combines them; with none, General is the score.",
  painPointSubmission:
    "Any project member: everyone with access to the project can submit a Pain Point.\nPain Point Managers only: only Pain Point Managers and project managers can submit; other members raise an Enhancement Request where Product Feedback is enabled.\nEditing and triage are always for Pain Point Managers.",
  painPointSubmissionProject:
    "Inherit: use the parent project's setting, else the organisation default, else Pain Point Managers only.\nAny project member: everyone with access to the project can submit a Pain Point.\nPain Point Managers only: only Pain Point Managers and project managers can submit.\nEditing and triage are always for Pain Point Managers.",
  priority: "How important this is compared with other items of the same kind.",
  strategyTimeHorizon: "The period the strategy plans for.",
  strategyType:
    "Strategy: a plan of action.\nFuture state: the intended end state, with a target date.\nA type the organisation or project added is listed too. The type sets the prefix a new record's code is numbered with, and a record keeps its code when its type changes.",
  strategyTargetDate: "The date by which the Strategy, or the future state it describes, is intended to be reached.",
  openQuestionDueDate: "The date by which an answer is needed, or when the question should next be reviewed.",
  painPointDateIdentified: "When the Pain Point was first noticed. Today's date is used when this is left blank on creation.",
} as const;
