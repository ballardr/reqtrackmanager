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
  defaultFailure:
    "What happens when a task or sub-process with no failure path of its own fails, such as who is told and what is stopped. With it, no activity needs a failure path before the workflow is activated.",
  defaultFailureStep:
    "The step of this workflow that deals with such a failure, if one does. It counts as reachable in the flow check. Available once the default failure mode is described.",
  flowCheck:
    "Whether the workflow says what happens at every step, including on failure.\nError: stops the workflow being submitted or activated.\nWarning: worth correcting, and stops nothing.\nA draft is never stopped from being saved.",
  contentProject:
    "What diagrams a workflow needs before it may be submitted or activated.\nInherit: follow the parent project's choice, else the organisation's.\nNot required: a missing or empty diagram is a warning.\nNo empty diagrams: a workflow may have no diagram, and each one it has needs a step.\nA diagram with steps required: at least one diagram, and no empty one.",
  contentOrg:
    "What diagrams a workflow needs before it may be submitted or activated: the rule of the organisation's own workflows and the default of every project.\nNot required: a missing or empty diagram is a warning.\nNo empty diagrams: a workflow may have no diagram, and each one it has needs a step.\nA diagram with steps required: at least one diagram, and no empty one.",
  contentLock: "Projects follow the organisation's diagram rule and cannot choose their own. Their choices apply again when this is turned off.",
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
    "What the step is, after BPMN 2.0.\nTask: work of no particular kind.\nUser task: work a person does using a system.\nService task: work a system does on its own.\nManual task: work a person does without a system.\nSend task: a message is sent.\nReceive task: a message is waited for.\nScript task: a script the system runs.\nBusiness rule task: a decision taken by stated rules.\nStart event: what starts the workflow.\nIntermediate event: something that happens part way.\nEnd event: how the workflow ends.\nExclusive gateway: one of several paths is taken.\nParallel gateway: every path is taken.\nInclusive gateway: one or more paths are taken.\nEvent-based gateway: the path depends on which event happens first.\nComplex gateway: a path rule the other gateways cannot express.\nCall activity: another workflow is carried out.\nSub-process: a group of steps treated as one.\nTransaction: steps that all succeed or are all undone.\nAd-hoc sub-process: steps carried out in no fixed order.\nData object: information used or produced.\nAnnotation: a note.\nBlueprint step: a cell of a service blueprint.",
  stepLane: "The pool or lane the step sits in, usually the role or system that carries it out. Lanes are added on the diagram.",
  laneKind: "Pool: a participant in the workflow, such as an organisation.\nLane: a role or system within it.",
  flowKind:
    "Sequence: the next step.\nMessage: information passed between participants.\nAssociation: a note or data object belongs to a step.\nFailure: the route taken when the first step fails.",
  flowLabel: "Words on the connection, such as the condition under which this path is taken.",
  diagramKind:
    "Written: an ordered outline of steps in words.\nBPMN: a process drawing in BPMN 2.0 notation, whose elements are the steps.\nThe kind is chosen when the diagram is created.",
  bpmnAdd:
    "Adds a BPMN element at the next free position, or a pool or lane. An element can also be dragged onto the drawing.\nPool: a participant, such as an organisation. The first pool takes in what is drawn.\nLane: a role or system within the selected pool.",
  bpmnSelection:
    "The pool, lane, element or connection being changed. Choose it on the drawing or in the list. With the drawing focused, the arrow keys move the selected element or pool, Alt with an arrow key resizes a pool or lane, and Delete removes the selection.",
  bpmnName: "The words on the element, which are also the step's name. An event or gateway may be left unnamed; its step then takes the type's name.",
  bpmnConnect:
    "Draws a connection from here to the one chosen.\nSequence: between steps of one pool.\nMessage: between two pools.\nAssociation: with an annotation or data object.",
  bpmnFailurePath:
    "Draws the route taken when this task or sub-process fails: an error boundary event on it, connected to the step chosen. An activity needs one before the workflow can be activated, unless the workflow has a default failure mode.",
  bpmnContainer:
    "The pool or lane the element is in, usually the role or system that carries out the step. Moving it to another pool turns its connections between sequence and message connections.",
  bpmnArrange:
    "Lays the drawing out again from left to right, keeping every element in its pool and lane and routing every connection afresh. Undo restores the earlier layout.",
  bpmnImportFile:
    "A BPMN 2.0 file (.bpmn or .xml) of at most 1 MB, such as one exported by another modelling tool. A file with no layout is laid out automatically.",
  bpmnContainerName: "The name written on the pool or lane, usually an organisation, a role or a system.",
  bpmnSnap: "On: an element that is moved lands on the grid.\nOff: it stays where it is dropped.\nHold Shift while dragging to reverse this once.",
  bpmnUnplaced:
    "Steps of this diagram that are not drawn, usually because their element was removed while they had links or comments. Place puts one back on the drawing.",
  bpmnLinkedSteps:
    "Keep them: the steps stay in the outline, not on the drawing, with their links and comments.\nDelete them and their links: the steps are removed and their codes are not used again.",
  bpmnDiagramOutline:
    "The steps of one BPMN diagram, in the same order as the outline records them. Changing a step here changes its element on the drawing.",
  revisionView:
    "Draft revision: the content being written.\nActive version: the content that is still in use.",
  approvalProject:
    "Whether a workflow needs approval before it becomes active.\nInherit: follow the parent project's choice, else the organisation's default.\nApproval required: an author submits a workflow and a Workflow Approver activates it.\nApproval not required: an author activates a workflow directly.\nWhether a person may approve a workflow they created follows the approval separation settings.",
  approvalOrg:
    "Whether workflows need approval before they become active: the setting of the organisation's own workflows and the default of every project.",
  approvalLock: "Projects follow the organisation's setting and cannot choose their own. Their choices apply again when this is turned off.",
} as const;
