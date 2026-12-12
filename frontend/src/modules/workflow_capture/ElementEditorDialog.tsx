/**
 * Module: modules/workflow_capture/ElementEditorDialog
 *
 * The dialog that edits one element opened on a diagram (the BPMN canvas or the Service blueprint grid): a step, a
 * connection, a pool or lane, or a stage.
 *
 * Responsibilities:
 * - Draw the shared `Modal` (centred, wide enough for two columns of fields, movable by its header so the diagram can be
 *   seen beside it) with the element's name and its code muted at the start, the actions menu, Save and Close.
 * - Hold a staged copy of the content, so the fields change the copy and nothing reaches the page until Save (one undo
 *   step); Close with unsaved changes asks first, as every form dialog does.
 * - Block Save, with the reason, while the staged name is empty or a pool or lane name repeats one of its scope.
 * - Offer the element's actions in the menu with their confirmations: delete (every kind) and Add lane (a pool).
 *
 * Design decisions:
 * - An action that changes the structure (delete, Add lane, Make explicit) is stored in the page at once together with
 *   the staged changes, because it ends the editing of that element or cannot be seen in the dialog; the dialog then
 *   closes, or stays open on the staged copy when the element still exists.
 * - A viewer who may not change the content sees the same fields unavailable, with Close only.
 * - A step's tags, links and comments are records of their own and are stored as they are changed, as everywhere on a
 *   record's page; they are not part of the staged content.
 * - One place key (`workflow-element`) serves every kind, so the dialog opens where it was last left.
 *
 * External dependencies: `Modal`, `FormActions`, `ActionMenu`, `ConfirmDialog`, `SelectionEditor`, `contentModel`.
 */
import { useEffect, useRef, useState } from "react";

import { ActionMenu, type ActionMenuItem } from "../../components/ActionMenu";
import { CellText } from "../../components/CellText";
import { ConfirmDialog } from "../../components/ConfirmDialog";
import { FormActions } from "../../components/FormActions";
import { Modal } from "../../components/Modal";
import { useToast } from "../../context/ToastContext";
import type { WorkflowApi, WorkflowScope } from "./api";
import {
  addLane, freeName, laneNameProblem, removeFlow, removeLane, removeStage, removeStep, updateFlow, updateLane,
  updateStage, updateStep,
} from "./contentModel";
import { SelectionEditor } from "./SelectionEditor";
import { StepDeleteDialog } from "./StepSettings";
import { useStagedContent } from "./useStagedContent";
import type { WorkflowContent, WorkflowDetail } from "./types";
import type { WorkflowEditor } from "./useWorkflowEditor";
import { impliedEnds, type ViewSelection } from "./viewSelection";

/** What an element is called in the dialog's title, and the words drawn before its name. */
interface Heading {
  /** The kind in lower case, for the accessible name ("step", "connection", "pool", "lane", "stage"). */
  word: string;
  /** Muted words before the name: a step's code, else the kind. */
  prefix: string;
  name: string;
}

/**
 * @param content The content as the page holds it.
 * @param selection The element.
 * @param codeOf A step's code as the viewer sees it.
 * @returns How the element is titled, or `null` when it no longer exists.
 */
function headingOf(content: WorkflowContent, selection: ViewSelection, codeOf: (code: string) => string): Heading | null {
  const nameOf = (id: string) => content.steps.find((s) => s.id === id)?.name || "Unnamed step";
  if (selection.kind === "step") {
    const step = content.steps.find((s) => s.id === selection.id);
    return step ? { word: "step", prefix: step.unique_code ? codeOf(step.unique_code) : "Step", name: step.name || "Unnamed step" } : null;
  }
  if (selection.kind === "flow" || selection.kind === "implied") {
    const ends = selection.kind === "flow" ? content.flows.find((f) => f.id === selection.id) : impliedEnds(content, selection.id);
    return ends ? { word: "connection", prefix: "Connection", name: `${nameOf(ends.source_step_id)} → ${nameOf(ends.target_step_id)}` } : null;
  }
  if (selection.kind === "lane") {
    const lane = content.lanes.find((l) => l.id === selection.id);
    return lane ? { word: lane.kind, prefix: lane.kind === "pool" ? "Pool" : "Lane", name: lane.name || `Unnamed ${lane.kind}` } : null;
  }
  const stage = content.stages.find((s) => s.id === selection.id);
  return stage ? { word: "stage", prefix: "Stage", name: stage.name || "Unnamed stage" } : null;
}

/** Why the staged element cannot be saved: `blocked` while a required name is empty, `message` for a reason to show. */
interface Problem {
  blocked: boolean;
  message: string | null;
}

/**
 * @param content The staged content.
 * @param selection The element.
 * @returns What stops the staged element being saved, if anything.
 */
function elementProblem(content: WorkflowContent, selection: ViewSelection): Problem {
  const none: Problem = { blocked: false, message: null };
  const emptyOr = (name: string, message: string | null): Problem => (name.trim() === "" ? { blocked: true, message: null } : { blocked: message !== null, message });
  if (selection.kind === "step") {
    const step = content.steps.find((s) => s.id === selection.id);
    return step ? emptyOr(step.name, null) : none;
  }
  if (selection.kind === "lane") {
    const lane = content.lanes.find((l) => l.id === selection.id);
    return lane ? emptyOr(lane.name, laneNameProblem(content, lane.name, lane.kind, lane.pool_id, lane.id)) : none;
  }
  if (selection.kind === "stage") {
    const stage = content.stages.find((s) => s.id === selection.id);
    return stage ? emptyOr(stage.name, null) : none;
  }
  return none;
}

/**
 * @param content The staged content.
 * @param selection The element.
 * @returns The content with the element's typed text trimmed, as a form's Save trims what was typed.
 */
function tidy(content: WorkflowContent, selection: ViewSelection): WorkflowContent {
  if (selection.kind === "step") {
    const step = content.steps.find((s) => s.id === selection.id);
    return step && step.name !== step.name.trim() ? updateStep(content, step.id, { name: step.name.trim() }) : content;
  }
  if (selection.kind === "flow") {
    const flow = content.flows.find((f) => f.id === selection.id);
    return flow && flow.label !== flow.label.trim() ? updateFlow(content, flow.id, { label: flow.label.trim() }) : content;
  }
  if (selection.kind === "lane") {
    const lane = content.lanes.find((l) => l.id === selection.id);
    return lane && lane.name !== lane.name.trim() ? updateLane(content, lane.id, { name: lane.name.trim() }) : content;
  }
  if (selection.kind === "stage") {
    const stage = content.stages.find((s) => s.id === selection.id);
    return stage && stage.name !== stage.name.trim() ? updateStage(content, stage.id, stage.name.trim()) : content;
  }
  return content;
}

/** A deletion waiting for its confirmation. */
interface Confirmation {
  title: string;
  message: string;
  confirmLabel: string;
  run: (content: WorkflowContent) => WorkflowContent;
}

/** What the dialog is given; see `ElementEditorDialog`. */
interface ElementEditorProps {
  content: WorkflowContent;
  editor: Pick<WorkflowEditor, "edit">;
  editable: boolean;
  client: WorkflowApi;
  scope: WorkflowScope;
  workflow: WorkflowDetail;
  projectId?: string;
  codeOf: (uniqueCode: string) => string;
  selection: ViewSelection;
  onSelect: (selection: ViewSelection | null) => void;
  showAreas: boolean;
  onClose: () => void;
}

/**
 * The staged editor of one element; it starts from the page's content when it is mounted, so a different element mounts a new one.
 *
 * @param content The edited content, as the page holds it.
 * @param editor The page's editor; Save stores the staged copy in it as one undo step.
 * @param editable Whether the viewer may change the content.
 * @param client The module's API.
 * @param scope The project or organisation the page is in.
 * @param workflow The workflow as the page loaded it.
 * @param projectId The project the page is in; omit on the organisation's pages.
 * @param codeOf A step's code as the viewer sees it.
 * @param selection The element being edited.
 * @param onSelect Selects something, or clears the selection with `null`.
 * @param showAreas Whether a lane's area is offered (the Service blueprint view groups lanes by area).
 * @param onClose Closes the dialog and leaves the element selected.
 */
function StagedElementEditor({
  content, editor, editable, client, scope, workflow, projectId, codeOf, selection, onSelect, showAreas, onClose,
}: ElementEditorProps) {
  const { showToast } = useToast();
  const { staged, dirty, edit, commit, save: store } = useStagedContent(content, editor);
  const [confirming, setConfirming] = useState<Confirmation | null>(null);
  const [deletingStep, setDeletingStep] = useState(false);
  const body = useRef<HTMLDivElement>(null);

  // The first field takes the focus, so typing starts at once; a viewer's dialog leaves it on Close.
  useEffect(() => {
    body.current?.querySelector<HTMLElement>("input:not([disabled]), textarea:not([disabled]), select:not([disabled])")?.focus({ preventScroll: true });
  }, []);

  /** Stores a structural change, then ends the editing of an element that no longer exists. */
  const remove = (change: (content: WorkflowContent) => WorkflowContent) => {
    commit(change);
    onSelect(null);
    onClose();
  };

  const heading = headingOf(content, selection, codeOf);
  const problem = elementProblem(staged, selection);
  const showsSave = editable && selection.kind !== "implied";
  const save = () => {
    store((c) => tidy(c, selection));
    onClose();
  };

  const items: ActionMenuItem[] = [];
  if (editable && selection.kind === "step") {
    items.push({ label: "Delete step", danger: true, onSelect: () => setDeletingStep(true) });
  } else if (editable && selection.kind === "flow") {
    items.push({
      label: "Delete connection", danger: true,
      onSelect: () => setConfirming({
        title: "Delete this connection?", message: "The connection is removed; the steps it joined stay.", confirmLabel: "Delete connection",
        run: (c) => removeFlow(c, selection.id),
      }),
    });
  } else if (editable && selection.kind === "lane") {
    const lane = content.lanes.find((l) => l.id === selection.id);
    if (lane?.kind === "pool") {
      items.push({
        label: "Add lane",
        onSelect: () => {
          commit((c) => addLane(c, {
            name: freeName(c.lanes.filter((l) => l.pool_id === lane.id).map((l) => l.name), "Lane"), kind: "lane", pool_id: lane.id,
          }).content);
          showToast(`A lane was added to ${lane.name}.`);
        },
      });
    }
    if (lane) {
      items.push({
        label: `Delete ${lane.kind}`, danger: true,
        onSelect: () => setConfirming({
          title: `Delete this ${lane.kind}?`,
          message: lane.kind === "pool"
            ? `${lane.name} and its lanes are removed. Steps set in them continue from the step above.`
            : `${lane.name} is removed. Steps set in it continue from the step above.`,
          confirmLabel: `Delete ${lane.kind}`,
          run: (c) => removeLane(c, lane.id),
        }),
      });
    }
  } else if (editable && selection.kind === "stage") {
    const stage = content.stages.find((s) => s.id === selection.id);
    if (stage) {
      items.push({
        label: "Delete stage", danger: true,
        onSelect: () => setConfirming({
          title: "Delete this stage?", message: `${stage.name} is removed. Steps set in it continue from the step above.`, confirmLabel: "Delete stage",
          run: (c) => removeStage(c, stage.id),
        }),
      });
    }
  }

  if (!heading) return null;
  const step = selection.kind === "step" ? content.steps.find((s) => s.id === selection.id) : undefined;
  return (
    <>
      <Modal
        title={`Edit ${heading.word}: ${heading.name}`}
        heading={(
          <span className="row" style={{ gap: "var(--space-2)", flexWrap: "nowrap", minWidth: 0 }}>
            <span className="text-muted" style={{ flex: "none" }}>{heading.prefix}</span>
            <CellText lines={2}>{heading.name}</CellText>
          </span>
        )}
        size={selection.kind === "step" ? "lg" : "md"} movable="workflow-element"
        dirty={showsSave ? dirty : undefined} onClose={onClose}
      >
        {showsSave && (
          <FormActions
            error={problem.message} onCancel={onClose} onSave={save} saveDisabled={!dirty || problem.blocked}
          >
            {items.length > 0 && <ActionMenu triggerLabel={`Actions for ${heading.word} ${heading.name}`} items={items} />}
          </FormActions>
        )}
        <div ref={body}>
          <SelectionEditor
            content={staged} editor={{ edit }} commit={commit} editable={editable} client={client} scope={scope} workflow={workflow}
            projectId={projectId} selection={selection} onSelect={onSelect} showAreas={showAreas}
          />
        </div>
      </Modal>
      {confirming && (
        <ConfirmDialog
          title={confirming.title} message={confirming.message} confirmLabel={confirming.confirmLabel}
          onCancel={() => setConfirming(null)}
          onConfirm={() => { const { run } = confirming; setConfirming(null); remove(run); }}
        />
      )}
      {deletingStep && step && (
        <StepDeleteDialog
          step={step} codeOf={codeOf} onCancel={() => setDeletingStep(false)}
          onConfirm={(children) => { setDeletingStep(false); remove((c) => removeStep(c, step.id, children)); }}
        />
      )}
    </>
  );
}

/**
 * The dialog of an element opened on a diagram. A change of element (Make explicit selects the new connection) starts a
 * fresh staged copy from the page's content.
 *
 * @param props See `ElementEditorProps`: the page's content and editor, what the viewer may do, the API and scope, the
 *   workflow, the element selected, how to select, and how to close the dialog (the element stays selected).
 */
export function ElementEditorDialog(props: ElementEditorProps) {
  return <StagedElementEditor key={`${props.selection.kind}:${props.selection.id}`} {...props} />;
}
