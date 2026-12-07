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
  derivedFrom:
    "The workflow this one was drawn up from, recorded as a reference only: nothing is copied from it. It affects the Derived from column of the lists. Typically the current workflow a proposal replaces.",
  owner: "The person or group accountable for keeping this workflow accurate.",
  outline:
    "The steps of one diagram in order, with the lane each sits in and the connections between them. A written diagram is only this outline.",
  versions:
    "Copies of the workflow with its diagrams, kept at each change of state and on request. The version marked Active is the one still in use while a revision is pending.",
  purpose: "Why the workflow exists: the outcome it is meant to achieve. Typically one or two sentences.",
  description: "The written account of how the work is done, in prose. The ordered steps are recorded in the outline below it.",
  diagramPrimary:
    "The primary diagram is listed first, and a step imported with no diagram named is added to it. A workflow has one primary diagram; to change it, mark another one.",
  stepDescription: "What happens in this step, who is involved and what it needs. Shown in the outline.",
  stepType:
    "What the step is, after BPMN 2.0.\nTask: work of no particular kind.\nUser task: work a person does using a system.\nService task: work a system does on its own.\nManual task: work a person does without a system.\nSend task: a message is sent.\nReceive task: a message is waited for.\nStart event: what starts the workflow.\nIntermediate event: something that happens part way.\nEnd event: how the workflow ends.\nExclusive gateway: one of several paths is taken.\nParallel gateway: every path is taken.\nInclusive gateway: one or more paths are taken.\nCall activity: another workflow is carried out.\nSub-process: a group of steps treated as one.\nData object: information used or produced.\nAnnotation: a note.\nBlueprint step: a cell of a service blueprint.",
  stepLane: "The pool or lane the step sits in, usually the role or system that carries it out. Lanes are added on the diagram.",
  laneKind: "Pool: a participant in the workflow, such as an organisation.\nLane: a role or system within it.",
  flowKind:
    "Sequence: the next step.\nMessage: information passed between participants.\nAssociation: a note or data object belongs to a step.\nFailure: the route taken when the first step fails.",
  flowLabel: "Words on the connection, such as the condition under which this path is taken.",
  revisionView:
    "Draft revision: the content being written.\nActive version: the content that is still in use.",
  approvalProject:
    "Whether a workflow needs approval before it becomes active.\nInherit: follow the parent project's choice, else the organisation's default.\nApproval required: an author submits a workflow and a Workflow Approver activates it.\nApproval not required: an author activates a workflow directly.\nWhether a person may approve a workflow they created follows the approval separation settings.",
  approvalOrg:
    "Whether workflows need approval before they become active: the setting of the organisation's own workflows and the default of every project.",
  approvalLock: "Projects follow the organisation's setting and cannot choose their own. Their choices apply again when this is turned off.",
} as const;
