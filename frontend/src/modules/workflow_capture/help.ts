/**
 * Module: modules/workflow_capture/help
 *
 * The explanations behind the `(?)` buttons of the module's screens. A text about a closed list of values describes
 * every value, one per line.
 */
export const WORKFLOW_HELP = {
  perspective:
    "Current: how the work is done today.\nProposed: how it is suggested the work should be done.",
  status:
    "Draft: still being written.\nIn review: waiting for a decision.\nActive: agreed and in use.\nArchived: kept for the record and no longer used.\nRevision pending: a draft change to an active workflow is being written; the active version is still in use.",
  derivedFrom: "The workflow this one was drawn up from.",
  owner: "The person or group accountable for keeping this workflow accurate.",
  outline:
    "The steps of one diagram in order, with the lane each sits in and the connections between them. A written diagram is only this outline.",
  versions:
    "Copies of the workflow with its diagrams, kept at each change of state and on request. The version marked Active is the one still in use while a revision is pending.",
  revisionView:
    "Draft revision: the content being written.\nActive version: the content that is still in use.",
  approvalProject:
    "Whether a workflow needs approval before it becomes active.\nInherit: follow the parent project's choice, else the organisation's default.\nApproval required: an author submits a workflow and a Workflow Approver activates it.\nApproval not required: an author activates a workflow directly.\nWhether a person may approve a workflow they created follows the approval separation settings.",
  approvalOrg:
    "Whether workflows need approval before they become active: the setting of the organisation's own workflows and the default of every project.",
  approvalLock: "Projects follow the organisation's setting and cannot choose their own. Their choices apply again when this is turned off.",
} as const;
