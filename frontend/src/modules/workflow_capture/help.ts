/**
 * Module: modules/workflow_capture/help
 *
 * The explanations behind the `(?)` buttons of the module's screens. A text about a closed list of values describes
 * every value, one per line.
 */
export const WORKFLOW_HELP = {
  laneLabel:
    "What drawings and their downloads write on a pool or lane that has an actor.\nLane name: the name typed for the lane.\nLane name and actor: the name, then the actor in brackets.\nActor: the actor in place of the name.\nA lane with no actor always shows its name.",
  laneActor:
    "The Persona, Stakeholder, Stakeholder Group or architecture element the lane stands for. The workflow is linked to that record, and the link appears in the Links panel of both. A downloaded picture names a Stakeholder only where the organisation's policy and your permissions allow personal data, and otherwise shows the record's code.",
  perspective:
    "Current: how the work is done today.\nProposed: how it is suggested the work should be done.",
  status:
    "Draft: still being written.\nIn review: waiting for a decision.\nActive: agreed and in use.\nArchived: kept for the record and no longer used.\nRevision pending: a draft change to an active workflow is being written; the active version is still in use.",
  derivedFrom:
    "The workflow this one was drawn up from. Deriving a proposal copies the source's diagrams and steps once, with no links, comments or tags; the two are then changed separately. Typically the current workflow a proposal replaces.",
  adoptedAt: "When this proposal was adopted as the current workflow, shown in your browser's time zone.",
  proposals:
    "Workflows drawn up from this one that you may open. Adopting an active proposal makes it the current workflow.",
  deriveSource:
    "Approved content: the version that is in use.\nDraft content: the workflow as it stands now, including changes that have not been approved. It is available only for a workflow that belongs to this project or organisation.",
  deriveTitle: "The proposal's title. Left empty, it is the source's title followed by (proposed).",
  adopt:
    "Makes this proposal the current workflow: its perspective changes from Proposed to Current and the time is recorded. The workflow it was derived from is left as it is unless you archive it here.",
  adoptArchive:
    "Archives the workflow this proposal was derived from in the same change, so only one of the two stays in use. Unavailable when steps still call its diagrams.",
  adoptComment: "Why the proposal is adopted. Kept with the version and the approval record.",
  relatedRecords:
    "The Pain Points, Risks and other records linked to the source workflow or to its steps, which you may open. Nothing is linked to the proposal until you choose Link to proposal or Link to step.",
  relatedType: "Which kind of record to list. All types shows each kind, with how many there are.",
  relatedStep: "The step of the proposal the link is made to. With no step chosen, the link is made to the whole proposal.",
  compareSides: "The workflow as it is today. Choosing a proposal first chooses the workflow it was derived from, which can then be changed.",
  compareProposals: "The proposals to show beside the current workflow, one column each. Tick several to compare competing proposals.",
  compareLinked: "The Pain Points linked to this workflow or to its steps that you may open. A proposal shows the ones that were linked to it.",
  addresses: "Records the proposal is meant to resolve. An Addresses link shows in the Links panel of both records.",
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
  call:
    "The diagram carried out as this step: of this workflow, of another workflow of this project or its project tree, or of the organisation. Its workflow lists this step under Used by, and a diagram cannot be deleted or archived while it is called.",
  usedBy: "The steps that call this diagram. It cannot be deleted, and its workflow cannot be archived, until those calls are removed.",
  publishedFrom: "The project workflow this organisation workflow was published from. Publishing that workflow again can replace this content.",
  publishedCopies: "The organisation workflows published from this one. A later change here does not reach them until it is published again.",
  publishSource:
    "Approved content: the version that is in use.\nDraft content: the workflow as it stands now, including changes that have not been approved.",
  publishMode:
    "Update the organisation copy: its content is replaced, its current content is kept as a version, and it returns to draft.\nCreate a new organisation workflow: another copy is made and the existing one is left unchanged.",
  publishCalls:
    "An organisation workflow can call organisation diagrams only.\nCall the organisation copy: the step calls the matching diagram of the published copy.\nPublish without the call: the step is copied with no call, and a call activity becomes a task.",
  publishRemovedSteps:
    "Keep them: the steps stay in the organisation workflow's outline, off the diagram, with their links and comments.\nDelete them and their links: the steps are removed and their codes are not used again.",
  stepLane: "The pool or lane the step sits in, usually the role or system that carries it out. Lanes are added on the diagram.",
  laneKind: "Pool: a participant in the workflow, such as an organisation.\nLane: a role or system within it.",
  flowKind:
    "Sequence: the next step.\nMessage: information passed between participants.\nAssociation: a note or data object belongs to a step.\nFailure: the route taken when the first step fails.",
  flowLabel: "Words on the connection, such as the condition under which this path is taken.",
  diagramKind:
    "Written: an ordered outline of steps in words.\nBPMN: a process drawing in BPMN 2.0 notation, whose elements are the steps.\nService blueprint: a grid of lanes and stages showing what the customer does and what is done to serve them.\nThe kind is chosen when the diagram is created.",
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
  blueprintArea:
    "The part of the blueprint the lane belongs to. Lanes are kept in this order, and a line is drawn where one part ends and the next begins.\nPhysical evidence: what the customer sees or receives.\nCustomer actions: what the customer does.\nFrontstage actions: what staff or systems do in view of the customer.\nBackstage actions: what they do out of view.\nSupport processes: what the work depends on.",
  blueprintAdd:
    "Step: added to the cell of the selected step, or to the first cell.\nLane: a row, added to the part of the selected lane.\nStage: a column, added at the right.",
  blueprintSelection:
    "The stage, lane or step being changed. Choose it on the grid or in the list. With a selected step focused on the grid, the arrow keys move it to the next cell (up and down first reorder it within its cell), Delete removes it and Escape clears the selection. A step can also be dragged to another cell.\nA step shows the code of each Pain Point linked to it that you may view, then its tags. Open a step to link a Pain Point or add a tag, such as fail point.",
  blueprintStepName: "The words in the step's box, which are also the step's name.",
  blueprintStepLane: "The row the step is in. A step is on the grid when it has both a lane and a stage.",
  blueprintStepStage: "The column the step is in: where in the course of the service it happens.",
  blueprintConnect: "Draws a connection from this step to the one chosen.",
  blueprintLaneName: "The name down the side of the row, usually who or what acts in it.",
  blueprintStageName: "The name above the column: one part of the service in the order it happens, such as Arrive or Pay.",
  blueprintUnplaced:
    "Steps of this diagram that are not on the grid, because they have no lane or no stage. Place puts one in the first cell.",
  blueprintDiagramOutline:
    "The steps of one service blueprint, in the order the outline records them, each with its lane and stage. The grid is opened with Open diagram.",
  autosave:
    "On: changes are saved a few seconds after you stop editing. On an active workflow the first save starts a draft revision.\nOff: changes are kept as a draft in this browser until you press Save, and Discard changes puts the saved content back.\nThe setting is yours and applies to every diagram.",
  revisionView:
    "Draft revision: the content being written.\nActive version: the content that is still in use.",
  approvalProject:
    "Whether a workflow needs approval before it becomes active.\nInherit: follow the parent project's choice, else the organisation's default.\nApproval required: an author submits a workflow and a Workflow Approver activates it.\nApproval not required: an author activates a workflow directly.\nWhether a person may approve a workflow they created follows the approval separation settings.",
  approvalOrg:
    "Whether workflows need approval before they become active: the setting of the organisation's own workflows and the default of every project.",
  reviewGuardProject:
    "What happens when a workflow is changed while it is in review. It stays in review either way, and an approval of a page read before the change is refused.\nInherit: follow the parent project's choice, else the organisation's.\nNot guarded: the content is approved as changed.\nGuarded: the workflow is marked Changed since submission, and where a separate approver is required, whoever changed it cannot approve it.\nChild projects with no choice of their own follow this one.",
  reviewGuardOrg:
    "Guards workflows that are changed while in review: the setting of the organisation's own workflows and the default of every project. A guarded workflow is marked Changed since submission, and where a separate approver is required, whoever changed it cannot approve it.",
  reviewGuardLock: "Projects follow the organisation's review guard and cannot choose their own. Their choices apply again when this is turned off.",
  approvalLock: "Projects follow the organisation's setting and cannot choose their own. Their choices apply again when this is turned off.",
} as const;
