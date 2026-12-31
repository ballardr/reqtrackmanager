/**
 * Module: modules/workflow_capture/WorkflowOutline
 *
 * A workflow's steps as an outline: the tree of steps in order with each step's type, pool, lane and stage, and where the
 * viewer may change the workflow, its editor. A step is moved by dragging its grip, lifting it with the keyboard or a menu
 * of one-step moves on the grip, all through the shared `RowReorder`.
 *
 * Responsibilities:
 * - Show the tree of steps through the shared `TreeRow`, with child steps under their parent that can be folded away
 *   and a guide line from the parent's chevron down its children.
 * - Add, edit, move (reorder and nest) and delete steps, and add, edit and delete connections, in the edited content.
 * - Say what a move changed beyond the step's own place: its new number, the steps that now continue from another pool, lane
 *   or stage, and the connections the order implies that were added or removed (`moveEffects`).
 * - Show a step's connections, explicit and implied, in a card opened by hovering or focusing the step, and in the dialog
 *   of the step's actions menu where they are changed.
 * - Draw the connections as the Flow column, a branch graph beside the rows (`flowGraph`, `FlowGraphCell`):
 *   hovering or focusing a row or a line highlights the connection and the rows it joins, and a click on a line opens the
 *   connection where the viewer may change it.
 * - Show what each step calls and which steps elsewhere call the workflow.
 * - Open a step beside the page, as text or, where the viewer may change it, as its fields.
 *
 * Design decisions:
 * - Steps are moved only while the table is in outline order: moving a row of a re-sorted table would not move it where
 *   it appears to go, so the grip is unavailable, with its reason, while the table is sorted otherwise. A row under a
 *   folded step is not shown and so is not a drop place; a step that calls a workflow takes no children.
 * - The outline changes the same edited content as the BPMN and Blueprint views, so a change made here is drawn there and
 *   one Save stores them all.
 * - A step's place and stage are shown as the step has them in effect; one it continues from the step above is muted.
 * - The Flow column is the first data column (after the grip) and the Step column, the step's place in the outline (`2.1`,
 *   derived and never stored; heading "Step", "Step number" in the chooser), follows it; both are shown by default. Sorting
 *   by Step is the outline order, and a click on its header reverses the outline into a flat list.
 * - The Flow and Step columns have fixed widths (`FLOW_WIDTH`, `STEP_WIDTH`) so the room goes to the name; automatic table
 *   sizing would give the Step column the width of its unwrapped heading.
 * - Type, Calls and Code start hidden; Pool and Lane start hidden while every step has the same one, because a column that
 *   never differs says nothing; Waits for starts hidden until a step has a trigger. A saved column choice wins.
 * - The Code is optional because a step is a sub-record: it is found by its name, inside its workflow.
 * - The name is the control that opens a step, so it is the same whichever columns are shown; the row has no other
 *   trigger.
 * - The Flow column is never part of Sort by, Export or Import, and draws only in outline order: a re-sorted or filtered
 *   table has no "next row" for a line to join, so its cells are empty and its heading says why; it keeps its width then,
 *   because the heading and its help need the room. A folded parent draws the connections of its hidden steps against its
 *   own row. A saved column choice without Flow keeps it hidden.
 *
 * External dependencies: `DirectoryTable`, `TreeRow`, `RowReorder`, `HoverCard`, `contentModel`, `moveEffects`, `StepSettings`,
 * `StepDialogs`, `StepConnections`, `flowGraph`, `FlowGraphCell`.
 */
import { Plus } from "lucide-react";
import { useEffect, useMemo, useRef, useState, type ReactNode } from "react";

import { ActionMenu, type ActionMenuItem } from "../../components/ActionMenu";
import { Badge } from "../../components/Badge";
import { BadgeList } from "../../components/BadgeList";
import { CellText } from "../../components/CellText";
import { DetailCard } from "../../components/DetailCard";
import { DirectoryTable, type DirectoryColumn } from "../../components/DirectoryTable";
import { HoverCard } from "../../components/HoverCard";
import { MarkdownSummary } from "../../components/MarkdownSummary";
import { ReorderGrip, RowReorder, type ReorderRow, type RowMove } from "../../components/RowReorder";
import { movableRows, type MoveRules } from "../../components/reorderSlots";
import { ScopedRecordCode } from "../../components/ScopedRecordCode";
import { TreeRow } from "../../components/TreeRow";
import { treeGuides } from "../../components/treeGuides";
import { useToast } from "../../context/ToastContext";
import { useListSort } from "../../hooks/useListSort";
import type { SortState } from "../../components/sortState";
import { useOptionalColumns } from "../../hooks/useOptionalColumns";
import { markdownPlainText } from "../../utils/markdownPlain";
import { sortRows } from "../../utils/sortRows";
import type { WorkflowApi, WorkflowScope } from "./api";
import { CallLink, UsedBySection } from "./CallParts";
import { moveProblem, moveStep, removeStep, siblingsOf, isNew, outlineOrder } from "./contentModel";
import { moveEffects, moveMessage } from "./moveEffects";
import { WORKFLOW_HELP } from "./help";
import { NewStepDialog } from "./StepDialogs";
import { StepDeleteDialog, StepSettings } from "./StepSettings";
import { StepPanel } from "./StepPanel";
import { ConnectionGroups } from "./StepConnections";
import { NOT_CONNECTED } from "./bpmnCanvas";
import { isNotConnected } from "./connectionPlan";
import { connectionsOf } from "./connectionsOf";
import { flowEdges, layoutFlowGraph, routeThroughSubSteps, visibleAnchors, type PlacedEdge } from "./flowGraph";
import { FlowGraphCell } from "./FlowGraphCell";
import { codeRecord, EVENT_TRIGGER_LABEL, stepKindLabel, type Step, type WorkflowContent } from "./types";
import { useWorkflowCode } from "./useWorkflowCode";
import type { WorkflowEditor } from "./useWorkflowEditor";

/** What the pointer or focus is on: a row (all its connections) or one connection. */
type Active = { kind: "row"; id: string } | { kind: "edge"; key: string };

/** The Flow column's width: the room of the most lanes drawn (`MAX_FLOW_LANES`) and of its heading with its help. */
const FLOW_WIDTH = "4.5rem";

/** The Step column's width: its heading and a number a few levels deep, so the room goes to the name. */
const STEP_WIDTH = "4.5rem";

const STEP_SORT_KEYS = ["number", "code", "name", "type", "trigger", "pool", "lane", "stage", "calls", "description"] as const;

/** What an event waits for as one line: its trigger, then the words that say which (`Timer: 3 days`). */
const triggerText = (s: Step): string => (s.trigger_detail ? `${EVENT_TRIGGER_LABEL[s.trigger]}: ${s.trigger_detail}` : EVENT_TRIGGER_LABEL[s.trigger]);

/** A number as text that sorts by value, so `10` follows `9` and `1.10` follows `1.9`. */
const numberSortValue = (s: Step) => s.number.split(".").map((part) => part.padStart(6, "0")).join(".");

const stepSortValues = {
  number: numberSortValue,
  code: (s: Step) => s.unique_code,
  name: (s: Step) => s.name,
  type: (s: Step) => stepKindLabel(s),
  trigger: (s: Step) => (s.trigger === "none" ? null : triggerText(s)),
  pool: (s: Step) => s.pool_name,
  lane: (s: Step) => s.lane_name,
  stage: (s: Step) => s.stage_name,
  calls: (s: Step) => (s.call ? (s.call.locked ? "" : s.call.title) : null),
  description: (s: Step) => markdownPlainText(s.description),
};

/** What the viewer may change in the outline, and the means to change it. */
export interface OutlineEditing {
  editor: Pick<WorkflowEditor, "edit"> & Partial<Pick<WorkflowEditor, "undo">>;
  client: WorkflowApi;
  workflowId: string;
}

type Dialog =
  | { kind: "step"; under?: string | null; after?: string | null }
  | { kind: "delete"; step: Step };

const NOT_FOLDED: ReadonlySet<string> = new Set();

/** The steps in outline order, leaving out those under a folded step. */
function outlineRows(content: WorkflowContent, folded: ReadonlySet<string>): Step[] {
  const hidden = new Set<string>();
  return outlineOrder(content).filter((step) => {
    const under = step.parent_step_id !== null && (folded.has(step.parent_step_id) || hidden.has(step.parent_step_id));
    if (under) hidden.add(step.id);
    return !under;
  });
}

/**
 * @param content The workflow's content: the edited content, or a version's.
 * @param scope The project or organisation the page is in.
 * @param projectId The project the page is in; omit on the organisation's pages.
 * @param editing What the viewer may change; omit for a read-only outline.
 * @param highlightStepId A step to mark; it is brought into view when no step panel is open.
 * @param openStepId A step to show beside the page.
 * @param onOpenStep Opens a step beside the page, or closes it with `null`.
 * @param menu Rows of the card's actions menu that the page supplies (the step export and import), or a function that gives them for the
 *   sort in force, so an export follows the order shown.
 * @param bare Draws no card around the outline (a version's content in a dialog).
 * @param context Words only a screen reader hears, telling these cards from those of another workflow ("of WFL-001").
 */
export function WorkflowOutline({
  content, scope, projectId, editing, highlightStepId, openStepId, onOpenStep, menu, bare = false, context,
}: {
  content: WorkflowContent;
  scope: WorkflowScope;
  projectId?: string;
  editing?: OutlineEditing;
  highlightStepId?: string | null;
  openStepId?: string | null;
  onOpenStep?: (stepId: string | null) => void;
  menu?: ReactNode | ((sort: SortState) => ReactNode);
  bare?: boolean;
  context?: string;
}) {
  const listSort = useListSort("workflow_outline", STEP_SORT_KEYS, "number", true);
  const marked = useRef<HTMLSpanElement>(null);
  const [dialog, setDialog] = useState<Dialog | null>(null);
  const [folded, setFolded] = useState<ReadonlySet<string>>(new Set());
  const [active, setActive] = useState<Active | null>(null);
  const code = useWorkflowCode(content.steps.find((s) => s.organization_id)?.organization_id);
  const inOrder = listSort.sort.key === "number" && listSort.sort.direction === "asc";

  // The page is locked while a step's panel is open, so the marked step is centred when no panel is open and it is out
  // of view; a visible step does not move.
  useEffect(() => {
    const row = marked.current?.closest("tr");
    if (openStepId || !row) return;
    const { top, bottom } = row.getBoundingClientRect();
    const headerBottom = document.querySelector(".app-header")?.getBoundingClientRect().bottom ?? 0;
    if (top < headerBottom || bottom > window.innerHeight) row.scrollIntoView({ block: "center" });
  }, [openStepId]);

  const rows = useMemo(
    () => (inOrder ? outlineRows(content, folded) : sortRows(content.steps, listSort.sort, stepSortValues)),
    [content, folded, inOrder, listSort.sort],
  );
  const names = new Map(content.steps.map((s) => [s.id, `${s.unique_code ? `${code(s.unique_code)} ` : ""}${s.name}`]));
  const edit = editing?.editor.edit;
  const nameOf = (id: string) => names.get(id) ?? "";

  function stepMenu(step: Step): ActionMenuItem[] {
    if (!editing || !edit) return [];
    const items: ActionMenuItem[] = [
      { label: "Edit step", onSelect: () => onOpenStep?.(step.id) },
      { label: "Add step below", onSelect: () => setDialog({ kind: "step", after: step.id }) },
      { label: "Add child step", disabled: step.call !== null, title: step.call ? "A step that calls a workflow has no child steps." : undefined, onSelect: () => setDialog({ kind: "step", under: step.id }) },
    ];
    items.push({ label: "Delete step", danger: true, onSelect: () => setDialog({ kind: "delete", step }) });
    return items;
  }

  const { showToast } = useToast();
  /** The steps in outline order (every step while the table is sorted away, so each row can tell whether it has a move). */
  const reorderRows = useMemo<ReorderRow[]>(
    () => outlineRows(content, inOrder ? folded : NOT_FOLDED).map((s) => ({
      id: s.id, parentId: s.parent_step_id, depth: s.depth, childCount: siblingsOf(content, s.id).length, expanded: inOrder ? !folded.has(s.id) : true,
    })),
    [content, folded, inOrder],
  );
  const reorderRules: MoveRules = { allowParent: (moverId, parentId) => parentId === null || moveProblem(content, moverId, parentId) === null };
  const labelOfStep = (id: string) => {
    const step = content.steps.find((s) => s.id === id);
    return step ? `${step.number} ${step.name}` : "";
  };
  const moveTo = (move: RowMove) => {
    const moving = content.steps.find((s) => s.id === move.id);
    if (!moving || !edit) return;
    const place = { parent_step_id: move.parentId, position: move.position };
    const message = moveMessage(moving.name, moveEffects(content, moveStep(content, move.id, place), move.id));
    edit((c) => moveStep(c, move.id, place));
    const undo = editing?.editor.undo;
    showToast(message.text, "success", {
      details: message.details.length > 0 ? message.details : undefined,
      action: undo ? { label: "Undo", onClick: undo } : undefined,
    });
  };

  const guidesOf = useMemo(() => {
    const guides = inOrder ? treeGuides(rows.map((row) => row.depth)) : [];
    return new Map(rows.map((row, i) => [row.id, guides[i]]));
  }, [rows, inOrder]);
  const graph = useMemo(
    () => {
      if (!inOrder) return null;
      const visible = new Set(rows.map((r) => r.id));
      return layoutFlowGraph(rows.map((r) => r.id), routeThroughSubSteps(flowEdges(content), content.steps, visible), visibleAnchors(content.steps, visible));
    },
    [content, rows, inOrder],
  );
  // The connections and rows to highlight for what the pointer or focus is on.
  const lit = useMemo(() => {
    const edges = new Set<PlacedEdge>();
    const joined = new Set<string>();
    if (!graph || !active) return { edges, rows: joined };
    const order = rows.map((r) => r.id);
    for (const edge of graph.edges) {
      // A line drawn through sub-steps also belongs to the parent whose connection it is.
      const on = active.kind === "edge"
        ? edge.keys.includes(active.key)
        : order[edge.from] === active.id || order[edge.to] === active.id || (edge.through === true && edge.sourceId === active.id);
      if (!on) continue;
      edges.add(edge);
      joined.add(order[edge.from]);
      joined.add(order[edge.to]);
    }
    return { edges, rows: joined };
  }, [graph, active, rows]);
  const branches = inOrder && content.steps.some((s) => s.has_children);
  const toggleFold = (id: string) => setFolded((prev) => { const next = new Set(prev); if (next.has(id)) next.delete(id); else next.add(id); return next; });
  const sameForEvery = (value: (s: Step) => string | null) => new Set(content.steps.map(value)).size <= 1;
  const poolUniform = sameForEvery((s) => s.effective_pool_id);
  const laneUniform = sameForEvery((s) => s.effective_lane_id);
  const noTriggers = content.steps.every((s) => s.trigger === "none");

  /** The step's name as the control that opens it, in its tree row (the fold control and the guide lines of its depth). */
  const nameCell = (s: Step) => {
    const children = siblingsOf(content, s.id).length;
    const tied = connectionsOf(content, s.id);
    const text = (
      <span className="stack" style={{ gap: "var(--space-1)", minWidth: 0 }}>
        <span ref={s.id === highlightStepId ? marked : undefined}>
          {onOpenStep ? (
            <button type="button" className="directory-table-row-trigger" onClick={() => onOpenStep(s.id)}>
              <CellText lines={2}>{s.name}</CellText>
            </button>
          ) : <CellText lines={2}>{s.name}</CellText>}
        </span>
        {(s.id === highlightStepId || isNotConnected(content, s)) && (
          <BadgeList>
            {s.id === highlightStepId && <Badge tone="accent">Selected step</Badge>}
            {isNotConnected(content, s) && <Badge tone="warning">{NOT_CONNECTED}</Badge>}
          </BadgeList>
        )}
      </span>
    );
    const folded_ = folded.has(s.id);
    const body = inOrder ? (
      <TreeRow
        depth={s.depth} guides={guidesOf.get(s.id) ?? []} hasChildren={s.has_children} expanded={!folded_} name={s.name}
        toggleLabel={`${folded_ ? "Show" : "Hide"} the ${children} child ${children === 1 ? "step" : "steps"} of ${s.name}`}
        reserveToggle={branches} onToggle={() => toggleFold(s.id)}
      >
        {text}
      </TreeRow>
    ) : text;
    if (tied.length === 0) return body;
    return (
      <HoverCard
        focusable={false} focusWithin style={{ display: "flex", minWidth: 0 }}
        card={() => (
          <div className="hover-card__body">
            <ConnectionGroups connections={tied} ariaLabel={`connections of ${nameOf(s.id)}`} onOpenStep={onOpenStep} tabbable={false} />
          </div>
        )}
      >
        {body}
      </HoverCard>
    );
  };

  const columns: DirectoryColumn<Step>[] = [
    ...(editing && movableRows(reorderRows, reorderRules).size > 0 ? [{
      key: "reorder", label: "", fixedWidth: "3rem",
      render: (s: Step) => <ReorderGrip id={s.id} />,
    }] : []),
    {
      key: "flow", label: "Flow", optional: true, fixedWidth: FLOW_WIDTH,
      help: graph ? WORKFLOW_HELP.flowColumn : WORKFLOW_HELP.flowColumnUnavailable,
      render: (s) => {
        const row = graph?.rows.get(s.id);
        return row && graph ? (
          <FlowGraphCell graph={row} laneCount={graph.laneCount} active={lit.edges} dotActive={lit.rows.has(s.id)} clickable={Boolean(editing)} />
        ) : null;
      },
    },
    {
      key: "number", label: "Step", chooserLabel: "Step number", sortable: true, optional: true, fixedWidth: STEP_WIDTH,
      render: (s) => <span className="text-muted" style={{ overflowWrap: "anywhere" }}>{s.number}</span>,
    },
    {
      key: "code", label: "Code", sortable: true, optional: true, defaultHidden: true,
      render: (s) => (isNew(s.id) ? <span className="text-muted">New</span> : <ScopedRecordCode record={codeRecord(s)} />),
    },
    { key: "name", label: "Name", sortable: true, render: nameCell },
    { key: "type", label: "Type", sortable: true, optional: true, defaultHidden: true, render: (s) => stepKindLabel(s) },
    {
      key: "trigger", label: "Waits for", sortable: true, optional: true, defaultHidden: noTriggers, minWidth: "8rem", help: WORKFLOW_HELP.stepTrigger,
      render: (s) => (s.trigger === "none" ? <span className="text-muted">—</span> : <CellText lines={2}>{triggerText(s)}</CellText>),
    },
    {
      key: "pool", label: "Pool", sortable: true, optional: true, defaultHidden: poolUniform, minWidth: "6rem",
      render: (s) => <CellText lines={2}><span className={s.lane_id === null ? "text-muted" : undefined}>{s.pool_name ?? "—"}</span></CellText>,
    },
    {
      key: "lane", label: "Lane", sortable: true, optional: true, defaultHidden: laneUniform, minWidth: "6rem",
      render: (s) => <CellText lines={2}><span className={s.lane_id === null ? "text-muted" : undefined}>{s.lane_name ?? "—"}</span></CellText>,
    },
    {
      key: "stage", label: "Stage", sortable: true, optional: true, defaultHidden: true, minWidth: "6rem",
      render: (s) => <CellText lines={2}><span className={s.stage_id === null ? "text-muted" : undefined}>{s.stage_name ?? "—"}</span></CellText>,
    },
    {
      key: "calls", label: "Calls", sortable: true, optional: true, defaultHidden: true, minWidth: "8rem",
      render: (s) => (s.call ? <CallLink call={s.call} scope={scope} from={content.workflow_id} /> : <span className="text-muted">—</span>),
    },
    {
      key: "description", label: "Description", sortable: true, optional: true,
      render: (s) => (s.description ? <MarkdownSummary text={s.description} lines={2} /> : "—"),
    },
    ...(editing ? [{
      key: "actions", label: "", fixedWidth: "4rem",
      render: (s: Step) => <ActionMenu size="sm" triggerLabel={`Actions for ${s.unique_code ? code(s.unique_code) : s.name}`} items={stepMenu(s)} />,
    }] : []),
  ];
  const shown = useOptionalColumns("workflow_outline", columns, { empty: content.steps.length === 0 });
  // The graph's pointer and focus handling, row shading and fading run only while its column is drawn.
  const flowing = graph !== null && shown.columns.some((c) => c.key === "flow");

  /** Marks what the pointer or focus is on: a line (one connection) or else a row (all its connections). */
  function point(target: EventTarget | null) {
    let next: Active | null = null;
    if (target instanceof Element) {
      const edge = target.closest<HTMLElement>("[data-flow-edge]")?.dataset.flowEdge;
      const row = target.closest<HTMLElement>("[data-row-id]")?.dataset.rowId;
      next = edge ? { kind: "edge", key: edge } : row ? { kind: "row", id: row } : null;
    }
    setActive((prev) => (prev?.kind === next?.kind && JSON.stringify(prev) === JSON.stringify(next) ? prev : next));
  }

  /** Opens the editor of the step the clicked line leaves, where its connections are listed and changed. */
  function openConnection(target: EventTarget) {
    const key = target instanceof Element ? target.closest<HTMLElement>("[data-flow-edge]")?.dataset.flowEdge : undefined;
    const edge = key ? graph?.edges.find((e) => e.keys.includes(key)) : undefined;
    if (edge) onOpenStep?.(edge.sourceId);
  }

  const opened = content.steps.find((s) => s.id === openStepId);
  const body = (
    <>
      <RowReorder
        rows={reorderRows}
        enabled={inOrder}
        disabledReason="Sort by Step, ascending, to move steps."
        noun="step"
        labelOf={labelOfStep}
        {...reorderRules}
        onMove={moveTo}
      >
        <div
          className="flow-scope" data-flow-active={flowing && active ? "true" : undefined}
          onMouseOver={flowing ? (e) => point(e.target) : undefined} onMouseLeave={flowing ? () => point(null) : undefined}
          onFocus={flowing ? (e) => point(e.target) : undefined} onBlur={flowing ? () => point(null) : undefined}
          onClick={flowing && editing ? (e) => openConnection(e.target) : undefined}
        >
          {/* filter-not-needed: the steps of one workflow, read in order with the flow drawn beside them */}
          <DirectoryTable
            ariaLabel="Steps"
            columns={shown.columns}
            rows={rows}
            sort={listSort.sort}
            onSort={listSort.onHeaderSort}
            rowKey={(s) => s.id}
            alignTop
            rowExtras={flowing ? (s) => ({ rowId: s.id, className: lit.rows.has(s.id) ? "flow-row--linked" : undefined }) : undefined}
            placements={projectId ? { projectId, artefactType: "workflow_step", rowId: (s) => s.id, stored: (s) => !isNew(s.id) } : undefined}
            emptyState={<p className="text-muted">This workflow has no steps.</p>}
          />
        </div>
      </RowReorder>
      <UsedBySection usedBy={content.used_by} scope={scope} context={context} />
      {opened && onOpenStep && (
        <StepPanel
          step={opened} projectId={projectId && !isNew(opened.id) ? projectId : undefined} onClose={() => onOpenStep(null)}
          connections={<ConnectionGroups connections={connectionsOf(content, opened.id)} ariaLabel={`connections of ${nameOf(opened.id)}`} onOpenStep={onOpenStep} />}
          editing={editing && edit ? (
            <StepSettings
              step={opened} content={content} editor={editing.editor} editable client={editing.client} scope={scope}
              workflowId={editing.workflowId} projectId={projectId}
            />
          ) : undefined}
        />
      )}
      {editing && dialog?.kind === "step" && (
        <NewStepDialog
          content={content} editor={editing.editor} under={dialog.under} after={dialog.after}
          calls={{ client: editing.client, scope, workflowId: editing.workflowId }}
          onCreated={() => setDialog(null)} onCancel={() => setDialog(null)}
        />
      )}
      {editing && dialog?.kind === "delete" && (
        <StepDeleteDialog
          step={dialog.step} codeOf={code} onCancel={() => setDialog(null)}
          onConfirm={(children) => {
            const gone = dialog.step.id;
            setDialog(null);
            if (openStepId === gone) onOpenStep?.(null);
            edit?.((c) => removeStep(c, gone, children));
          }}
        />
      )}
    </>
  );
  if (bare) return <div className="stack">{body}</div>;
  return (
    <DetailCard
      heading="Steps"
      context={context}
      help={WORKFLOW_HELP.outline}
      action={
        <span className="row" style={{ gap: "var(--space-2)", alignItems: "center", flexWrap: "wrap" }}>
          {editing && (
            <button type="button" className="btn" onClick={() => setDialog({ kind: "step" })}>
              <Plus aria-hidden="true" /> New step
            </button>
          )}
          {typeof menu === "function" ? menu(listSort.sort) : menu}
          {shown.chooser}
        </span>
      }
    >
      {body}
    </DetailCard>
  );
}
