/**
 * Module: modules/workflow_capture/help
 *
 * The explanations behind the `(?)` buttons of the module's screens. A text about a closed list of values describes
 * every value, one per line.
 */
import { stepTypeHelpText } from "./stepTypes";

export const WORKFLOW_HELP = {
  flowColumn:
    "A branch graph of how the steps connect, drawn beside the rows. Each step is a dot; the main line joins a step to the one below it, and a connection that skips ahead or returns to an earlier step runs in a lane to the side, with an arrow at the step it reaches.\nSolid: on completion.\nDashed: on failure.\nDotted: a message, or an association with no arrow.\nWith a step's child steps shown, its connections run through them: thin lines enter its first child steps and leave its last ones for the step after it. Fold the step to see the direct line.\nConnections beyond four lanes are counted as +n.\nPoint at a row or a line to highlight the connection and the steps it joins.",
  flowColumnUnavailable:
    "Unavailable while the steps are sorted by another column: the graph follows the order of the outline. Sort by Step, ascending, to draw it.",
  laneLabel:
    "What drawings and their downloads write on a pool or lane that has an actor.\nLane name: the name typed for the lane.\nLane name and actor: the name, then the actor in brackets.\nActor: the actor in place of the name.\nA lane with no actor always shows its name.",
  lineNames:
    "Where the Service blueprint and its downloads write the labels of the lines drawn above areas.\nHeader column: at the left, in the column of lane names, level with each line.\nRight edge: above each line at the right edge; a connection that passes there can cross a name.\nHidden: the lines are drawn without names.",
  connectionRouting:
    "How connections that arrive at or leave from one side of a shape are drawn in the BPMN and Service blueprint views and their downloads.\nMerge: those that leave a side share a point and a stretch of line, and those that arrive on a side share one.\nSeparate: each connection has its own point on the side, and no two connections run along each other; short bends are drawn at an angle.\nIn both, connections in opposite directions between two shapes are always drawn apart.",
  boundarySymbol:
    "The mark drawn inside an error boundary event, the small circle on the edge of an activity where its failure path starts, in the BPMN view and its downloads.\nCross: an X; reads as a failure at a glance. This is not the BPMN notation's mark.\nLightning bolt: the mark BPMN 2.0 uses for an error event.\nExclamation mark: reads as a warning. This is not the BPMN notation's mark.\nA downloaded BPMN file names the element as an error boundary event whichever mark is chosen.",
  boundaryPosition:
    "Where an error boundary event is drawn relative to the edge of its activity.\nOn the edge: centred on the edge, half inside the box, the usual BPMN position.\nOutside the edge: wholly outside, touching the edge, so nothing overlaps the box.\nA person can still drag an event to another edge.",
  laneActor:
    "The Persona, Stakeholder, Stakeholder Group or architecture element the lane stands for. The workflow is linked to that record, and the link appears in the Links panel of both. A downloaded picture names a Stakeholder only where the organisation's policy and your permissions allow personal data, and otherwise shows the record's code.",
  status:
    "Draft: still being written.\nUnder review: waiting for a decision.\nApproved: approved by an approver and in use. It is read-only until a revision is started.\nWithdrawn: taken out of use, with a reason; kept for the record and no longer used.\nDraft revision and Revision under review: shown beside Approved while a change to an approved workflow is written or reviewed; the approved version is still in use. The list's status filter counts such a workflow as Approved.",
  copySource:
    "Approved content: the version that is in use.\nDraft content: the workflow as it stands now, including changes that have not been approved. It is available only for a workflow that belongs to this project or organisation.",
  copyTitle: "The copy's title. Left empty, it is the source's title followed by (copy).",
  copyReplaces:
    "Records that the copy replaces the source (a Supersedes link). When the copy is approved the source is withdrawn, unless another workflow calls it or the approver may not withdraw it; the approval stands either way. Available only where both workflows belong to one project.",
  replaces:
    "The workflows of this project that this one replaces. Approving this workflow withdraws each of them, unless another workflow calls it or the approver may not withdraw it.",
  replacedBy: "The workflows that replace this one. Approving one of them withdraws this workflow.",
  replacesChoice:
    "A workflow of this project that this one replaces. When this workflow is approved (or at once, if it already is) the chosen workflow is withdrawn, unless another workflow calls it.",
  relatedRecords:
    "The Pain Points, Risks and other records linked to the source workflow or to its steps, which you may open. Nothing is linked to this workflow until you choose Link to workflow or Link to step.",
  relatedSource:
    "The workflow whose links are listed. By default the workflow this one replaces; any workflow you can open may be chosen.",
  relatedType: "Which kind of record to list. All types shows each kind, with how many there are.",
  relatedStep:
    "The step of this workflow the link is made to. With no step chosen, the link is made to the whole workflow.",
  compareReadings:
    "The workflows, or versions of workflows, to show side by side, one column each. Choose two to four; the first is the one the others are read against.",
  compareVersion: "Which version of the workflow to read: the one in use, or a kept version.",
  compareLinked:
    "The Pain Points linked to this workflow or to its steps that you may open.",
  owner: "The person or group accountable for keeping this workflow accurate.",
  workflowType:
    "What kind of workflow this is, from the list the organisation and the project keep. Its definition appears under each type. A type can narrow Traceability rules and who may approve, and it cannot be changed while the workflow is Approved.",
  typeFilter: "Shows the workflows whose type is any of those ticked.",
  typeProject:
    "Whether a workflow needs a type. A project with no choice of its own follows its parent project, else the organisation; Use inherited value returns to that.\nOptional: a workflow may have no type.\nRequired to submit or approve: a workflow with no type cannot be submitted or approved; the flow check reports it.\nRequired when created: a new workflow needs a type, and the flow check also reports one without.",
  typeOrg:
    "Whether a workflow needs a type: the rule of the organisation's own workflows and the default of every project.\nOptional: a workflow may have no type.\nRequired to submit or approve: a workflow with no type cannot be submitted or approved.\nRequired when created: a new workflow needs a type.",
  typeLock:
    "Projects follow the organisation's rule for the type of a workflow and cannot choose their own. Their choices apply again when this is turned off.",
  defaultFailure:
    "What happens when a task or sub-process with no failure path of its own fails, such as who is told and what is stopped. With it, no activity needs a failure path before the workflow is approved.",
  defaultFailureStep:
    "The step of this workflow that deals with such a failure, if one does. It counts as reachable in the flow check. Available once the default failure mode is described.",
  flowCheck:
    "Whether the workflow says what happens at every step, including on failure.\nError: stops the workflow being submitted or approved.\nWarning: worth correcting, and stops nothing.\nA draft is never stopped from being saved.",
  noLongerValid:
    "The flow check found errors in this Approved workflow, such as a called workflow that was withdrawn since. It stays Approved. Opens the problems found.",
  contentProject:
    "What a workflow needs before it may be submitted or approved. A project with no choice of its own follows its parent project, else the organisation; Use inherited value returns to that.\nNot required: a workflow with no steps is a warning.\nSteps required: a workflow needs at least one step.",
  contentOrg:
    "What a workflow needs before it may be submitted or approved: the rule of the organisation's own workflows and the default of every project.\nNot required: a workflow with no steps is a warning.\nSteps required: a workflow needs at least one step.",
  contentLock:
    "Projects follow the organisation's rule for the content of a workflow and cannot choose their own. Their choices apply again when this is turned off.",
  outline:
    "The steps of the workflow in order, as a tree: a step can have child steps. Each step shows the pool, lane and stage it sits in, which it continues from the step above unless it names its own. Connections between steps are listed below the steps; the ones the order implies are marked Implied.\nTo move a step, drag its grip, or press Space on it and use the arrow keys (Right and Left change its parent); click the grip for a menu of moves. Moving needs the steps sorted by Step, ascending.",
  purpose:
    "Why the workflow exists: the outcome it is meant to achieve. Typically one or two sentences.",
  description:
    "The written account of how the work is done, in prose. The ordered steps are recorded in the outline.",
  stepDescription: "What happens in this step, who is involved and what it needs. Shown in the outline.",
  commonStepTypesProject:
    "The step types the type chooser lists first when a step is added or edited in this project; every other type is under More types. A project with no choice of its own follows its parent project, else the organisation; Use inherited value returns to that. At least one type stays chosen.",
  commonStepTypesOrg:
    "The step types the type chooser lists first for the organisation's own workflows, and the default of every project. Every other type is under More types. At least one type stays chosen.",
  commonStepTypesLock:
    "Projects use this list and cannot choose their own. A choice a project made earlier is kept and applies again when this is turned off.",
  stepTrigger:
    "What the event waits for or what causes it. It is a marker inside the event's symbol and never changes whether the event is drawn as a start, intermediate or end event.\nNone: nothing in particular.\nMessage or input: a message, or input from a form or another person.\nTimer: a point in time or a length of time.\nCondition: a condition becoming true.",
  stepTriggerDetail:
    "What the event waits for, in words: the message or input (Lab result received), how long (3 days) or the condition (Stock is below 5). Shown beside the event in the outline and written into a downloaded BPMN file.",
  stepFlowRole:
    "What the event does to the flow where the order of the steps cannot say.\nAutomatic: the order decides: the first step of a process starts it and the last ends it.\nStarts the flow here: a further entry to the process, with no connection from the step above.\nEnds the flow here: the flow ends at this event wherever it stands in the outline, with no connection to the step below.\nA connection you draw always wins over the role.",
  stepType: stepTypeHelpText(),
  call:
    "The workflow carried out as this step: another workflow of this project or its project tree, or of the organisation. That workflow lists this step under Used by, and it cannot be deleted or withdrawn while it is called. A step with child steps cannot call a workflow.",
  usedBy:
    "The steps that call this workflow. It cannot be deleted, and cannot be withdrawn, until those calls are removed.",
  publishedFrom:
    "The project workflow this organisation workflow was published from. Publishing that workflow again can replace this content.",
  publishedCopies:
    "The organisation workflows published from this one. A later change here does not reach them until it is published again.",
  publishSource:
    "Approved content: the version that is in use.\nDraft content: the workflow as it stands now, including changes that have not been approved.",
  publishMode:
    "Update the organisation copy: its content is replaced, its current content is kept as a version, and it returns to draft.\nCreate a new organisation workflow: another copy is made and the existing one is left unchanged.",
  publishCalls:
    "An organisation workflow can call organisation workflows only.\nCall the organisation copy: the step calls the matching published copy.\nPublish without the call: the step is copied with no call.",
  publishRemovedSteps:
    "Keep them: the steps stay in the organisation workflow with their links and comments.\nDelete them and their links: the steps are removed and their codes are not used again.",
  stepLane:
    "The lane the step sits in, a role or system within its pool. Choose one, or type a name to add a lane to the pool. Left empty, the step continues in the lane of the step above.",
  laneKind:
    "Pool: a participant in the workflow, such as an organisation.\nLane: a role or system within it.\nBoth are drawn as rows of the BPMN and Service blueprint views. A lane's pool, area and actor, and a pool's actor, are chosen on its row.",
  laneAdd:
    "Pool: adds a participant, such as an organisation.\nLane: adds a role or system that belongs to no pool; a lane is added to a pool from the pool's actions menu.\nThe new name is selected, so type to replace it.",
  flowKind:
    "Sequence: the next step.\nMessage: information passed between participants.\nAssociation: a note or data object belongs to a step.\nFailure: the route taken when the first step fails.",
  flowLabel: "Words on the connection, such as the condition under which this path is taken.",
  connectionReason:
    "On completion: the next step, when this one finishes.\nOn failure: the route taken when the first step fails.\nOn message: information passed to another participant.\nAssociated with: a note or data object that belongs to a step.",
  newStepConnections:
    "Comes from: the steps that lead to this one. The step is placed directly after the first of them, and the order of the steps connects it to its neighbours.\nGoes to: the steps this one leads to. A connection is stored only where the order cannot make it, such as a branch, a failure path or a message.",
  bpmnAdd:
    "Opens the form for a step of the type chosen, which comes from the selected step. A type can also be dragged onto the drawing.",
  bpmnConnect:
    "Draws a connection from here to the step chosen.\nSequence: between steps of one pool.\nMessage: between two pools.\nAssociation: with an annotation or data object.",
  bpmnFailurePath:
    "Draws the route taken when this task or sub-process fails: an error boundary event on it, connected to the step chosen. An activity needs one before the workflow can be approved, unless the workflow has a default failure mode.",
  bpmnArrange:
    "Clears every position set by dragging, so the layout is the automatic one. Undo restores the positions.",
  bpmnImportFile:
    "A BPMN 2.0 file (.bpmn or .xml) of at most 1 MB, such as one exported by another modelling tool. It becomes a new draft workflow; positions in the file are not kept, and what the workflow has no field for is listed before anything is created.",
  bpmnSnap:
    "On: an element that is moved lands on the grid.\nOff: it stays where it is dropped.\nHold Shift while dragging to reverse this once.",
  bpmnLinkedSteps:
    "Keep them: the steps stay in the workflow with their links and comments.\nDelete them and their links: the steps are removed and their codes are not used again.",
  blueprintAdd: "Adds a step to the stage and lane of the selected step, or to the first cell.",
  autosave:
    "On: changes are saved a few seconds after you stop editing. An approved workflow is read-only until a revision is started.\nOff: changes are kept as a draft in this browser until you press Save, and Discard changes puts the saved content back.\nThe setting is yours and applies to every diagram, workflow and overview.",
  reviewGuardProject:
    "What happens when a workflow is changed while it is under review. It stays under review either way, and an approval of a page read before the change is refused. A project with no choice of its own follows its parent project, else the organisation; Use inherited value returns to that.\nNot guarded: the content is approved as changed.\nGuarded: the workflow is marked Changed since submission, and where a separate approver is required, whoever changed it cannot approve it.\nChild projects with no choice of their own follow this one.",
  reviewGuardOrg:
    "Guards workflows that are changed while under review: the setting of the organisation's own workflows and the default of every project. A guarded workflow is marked Changed since submission, and where a separate approver is required, whoever changed it cannot approve it.",
  reviewGuardLock:
    "Projects follow the organisation's review guard and cannot choose their own. Their choices apply again when this is turned off.",
  stepName:
    "The words in the step: on the BPMN view the label of the shape, on the Service blueprint view the words in its box.",
  stepPool:
    "The pool the step sits in, a participant in the workflow such as an organisation. Choose one, or type a name to add a pool. Left empty, the step continues in the pool of the step above.",
  stepStage:
    "The stage of the service the step happens in, a column of the Service blueprint view. Choose one, or type a name to add a stage. Left empty, the step continues in the stage of the step above.",
  stepChildren:
    "Move up one level: the child steps stay, taking the place of the deleted step.\nDelete with this step: the child steps are removed too. A step with links or comments is asked about again when the change is saved.",
  lanePool: "The pool the lane belongs to, or No pool. Lane names are unique within a pool. Offered while the workflow has a pool.",
  laneName: "The name of the pool or lane. Pool names are unique in the workflow and lane names are unique within a pool.",
  stageName: "The name of the stage, written at the head of its column in the Service blueprint view.",
  laneArea:
    "The area (a band of the Service blueprint view, such as Customer actions or Backstage actions) the lane belongs to. Lanes are drawn grouped by area, in the order of the areas. Choose one, or type a name to add an area.",
  areas:
    "The bands of the Service blueprint view that lanes are grouped into, in order from the top, such as Customer actions and Backstage actions. A dashed line can be drawn above an area and given a label, such as Line of visibility. The five standard areas (Physical evidence, Customer actions, Frontstage actions, Backstage actions and Support processes) can be added in one step.",
  areaName: "The name of the area, written at the left of its band in the Service blueprint view.",
  areaLine: "Draws a dashed line across the Service blueprint view above this area. The line may have no label.",
  areaLineName: "The words written on the line above this area, such as Line of visibility. Unavailable until a line is drawn above the area; the Line names setting says where the label is written.",
  stages:
    "The columns of the Service blueprint view, in the order the service happens, such as Arrive or Pay. A step is placed in a stage.",
  connections:
    "The connections of a step: those leaving it and those reaching it, each with the step at the other end. A step is connected to the step below it unless it is an end event, has a connection of its own leaving it, or the one below is the target of a connection. Those implied connections are marked and can be made explicit.",
  views:
    "The tabs the workflow shows. Hiding a view removes its tab and keeps what it stores (positions on the BPMN view, stages on the Service blueprint view), so showing it again loses nothing.",
  viewOutline: "The steps as a tree with their pool, lane and stage.",
  bpmnView:
    "The workflow drawn in BPMN 2.0 notation, laid out automatically from the steps. A shape dragged to another place keeps that position; Arrange clears the positions.",
  blueprintView:
    "The workflow drawn as a service blueprint: stages across the top, lanes down the side grouped by area, and a step in each cell.",
  blueprintNoStage:
    "Steps with no stage in effect are drawn here. Choose a stage in a step's editor, or drag the step to a stage; this column is shown only while a step is in it.",
  blueprintNoLane:
    "Steps with no lane in effect are drawn here. Choose a lane in a step's editor, or drag the step to a lane; this row is shown only while a step is in it.",
} as const;
