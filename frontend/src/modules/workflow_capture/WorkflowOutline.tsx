/**
 * Module: modules/workflow_capture/WorkflowOutline
 *
 * A workflow's steps as an outline: the tree of steps in order with each step's type, pool, lane and stage, the
 * connections between steps, and where the viewer may change the workflow, its editor. Everything is reached by keyboard
 * through buttons and menus, with no dragging.
 *
 * Responsibilities:
 * - Show the tree of steps, with child steps under their parent that can be folded away.
 * - Add, edit, reorder, nest and delete steps, and add, edit and delete connections, in the edited content.
 * - Show the connections the outline implies and make one explicit.
 * - Show what each step calls and which steps elsewhere call the workflow.
 * - Open a step beside the page, as text or, where the viewer may change it, as its fields.
 *
 * Design decisions:
 * - Steps are moved only while the table is in outline order: moving a row of a re-sorted table would not move it where
 *   it appears to go.
 * - The outline changes the same edited content as the BPMN and Blueprint views, so a change made here is drawn there and
 *   one Save stores them all.
 * - A step's place and stage are shown as the step has them in effect; one it continues from the step above is muted.
 * - What a step calls is shown under its name: a column of its own would crowd the table for the few steps that call.
 *
 * External dependencies: `DirectoryTable`, `contentModel`, `StepSettings`, `StepDialogs`.
 */
import { ChevronDown, ChevronRight, Plus } from "lucide-react";
import { useEffect, useMemo, useRef, useState, type ReactNode } from "react";

import { ActionMenu, type ActionMenuItem } from "../../components/ActionMenu";
import { Badge } from "../../components/Badge";
import { BadgeList } from "../../components/BadgeList";
import { CellText } from "../../components/CellText";
import { DetailCard } from "../../components/DetailCard";
import { DirectoryTable, type DirectoryColumn } from "../../components/DirectoryTable";
import { HeadedSection } from "../../components/HeadedSection";
import { ItemRow } from "../../components/ItemRow";
import { MarkdownSummary } from "../../components/MarkdownSummary";
import { ScopedRecordCode } from "../../components/ScopedRecordCode";
import { useListSort } from "../../hooks/useListSort";
import { useOptionalColumns } from "../../hooks/useOptionalColumns";
import { markdownPlainText } from "../../utils/markdownPlain";
import { sortRows } from "../../utils/sortRows";
import type { WorkflowApi, WorkflowScope } from "./api";
import { CallLink, UsedBySection } from "./CallParts";
import { addFlow, moveProblem, moveStep, removeFlow, removeStep, siblingsOf, isNew, outlineOrder } from "./contentModel";
import { WORKFLOW_HELP } from "./help";
import { ConnectionDialog, NewStepDialog } from "./StepDialogs";
import { StepDeleteDialog, StepSettings } from "./StepSettings";
import { StepPanel } from "./StepPanel";
import { FLOW_KIND_LABEL, STEP_TYPE_LABEL, codeRecord, type Flow, type Step, type WorkflowContent } from "./types";
import { useWorkflowCode } from "./useWorkflowCode";
import type { WorkflowEditor } from "./useWorkflowEditor";

const STEP_SORT_KEYS = ["order", "code", "name", "type", "pool", "lane", "stage", "calls", "description"] as const;

const stepSortValues = {
  order: (s: Step) => s.position,
  code: (s: Step) => s.unique_code,
  name: (s: Step) => s.name,
  type: (s: Step) => STEP_TYPE_LABEL[s.step_type],
  pool: (s: Step) => s.pool_name,
  lane: (s: Step) => s.lane_name,
  stage: (s: Step) => s.stage_name,
  calls: (s: Step) => (s.call ? (s.call.locked ? "" : s.call.title) : null),
  description: (s: Step) => markdownPlainText(s.description),
};

/** What the viewer may change in the outline, and the means to change it. */
export interface OutlineEditing {
  editor: Pick<WorkflowEditor, "edit">;
  client: WorkflowApi;
  workflowId: string;
}

type Dialog =
  | { kind: "step"; under?: string | null; after?: string | null }
  | { kind: "delete"; step: Step }
  | { kind: "flow"; flow?: Flow; from?: string };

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
 * @param highlightStepId A step to mark and bring into view.
 * @param openStepId A step to show beside the page.
 * @param onOpenStep Opens a step beside the page, or closes it with `null`.
 * @param menu Rows of the card's actions menu that the page supplies (the step export and import).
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
  menu?: ReactNode;
  bare?: boolean;
  context?: string;
}) {
  const listSort = useListSort("workflow_outline", STEP_SORT_KEYS, "order", true);
  const marked = useRef<HTMLSpanElement>(null);
  const [dialog, setDialog] = useState<Dialog | null>(null);
  const [folded, setFolded] = useState<ReadonlySet<string>>(new Set());
  const code = useWorkflowCode(content.steps.find((s) => s.organization_id)?.organization_id);
  const inOrder = listSort.sort.key === "order" && listSort.sort.direction === "asc";

  useEffect(() => {
    marked.current?.scrollIntoView({ block: "center" });
  }, [highlightStepId]);

  const rows = useMemo(
    () => (inOrder ? outlineRows(content, folded) : sortRows(content.steps, listSort.sort, stepSortValues)),
    [content, folded, inOrder, listSort.sort],
  );
  const names = new Map(content.steps.map((s) => [s.id, `${s.unique_code ? `${code(s.unique_code)} ` : ""}${s.name}`]));
  const edit = editing?.editor.edit;
  const nameOf = (id: string) => names.get(id) ?? "";

  const nest = (step: Step) => {
    const above = siblingsOf(content, step.parent_step_id).find((s) => s.position === step.position - 1);
    return above && moveProblem(content, step.id, above.id) === null ? above : undefined;
  };

  function stepMenu(step: Step): ActionMenuItem[] {
    if (!editing || !edit) return [];
    const siblings = siblingsOf(content, step.parent_step_id);
    const index = siblings.findIndex((s) => s.id === step.id);
    const parent = content.steps.find((s) => s.id === step.parent_step_id);
    const above = nest(step);
    const items: ActionMenuItem[] = [
      { label: "Edit step", onSelect: () => onOpenStep?.(step.id) },
      { label: "Add step below", onSelect: () => setDialog({ kind: "step", after: step.id }) },
      { label: "Add child step", disabled: step.call !== null, title: step.call ? "A step that calls a workflow has no child steps." : undefined, onSelect: () => setDialog({ kind: "step", under: step.id }) },
    ];
    if (inOrder) {
      if (index > 0) items.push({ label: "Move up", onSelect: () => edit((c) => moveStep(c, step.id, { parent_step_id: step.parent_step_id, position: index - 1 })) });
      if (index < siblings.length - 1) items.push({ label: "Move down", onSelect: () => edit((c) => moveStep(c, step.id, { parent_step_id: step.parent_step_id, position: index + 1 })) });
      if (above) items.push({ label: "Make a child of the step above", onSelect: () => edit((c) => moveStep(c, step.id, { parent_step_id: above.id })) });
      if (parent) items.push({ label: "Move out of its parent", onSelect: () => edit((c) => moveStep(c, step.id, { parent_step_id: parent.parent_step_id, after_step_id: parent.id })) });
    }
    items.push({ label: "Connect from this step", onSelect: () => setDialog({ kind: "flow", from: step.id }) });
    items.push({ label: "Delete step", danger: true, onSelect: () => setDialog({ kind: "delete", step }) });
    return items;
  }

  const columns: DirectoryColumn<Step>[] = [
    { key: "code", label: "Code", sortable: true, render: (s) => (isNew(s.id) ? <span className="text-muted">New</span> : <ScopedRecordCode record={codeRecord(s)} />) },
    {
      key: "name", label: "Name", sortable: true,
      render: (s) => (
        <span ref={s.id === highlightStepId ? marked : undefined} className="row" style={{ gap: "var(--space-1)", flexWrap: "nowrap", alignItems: "flex-start", paddingInlineStart: inOrder ? `${s.depth * 1.25}rem` : undefined }}>
          {inOrder && s.has_children ? (
            <button
              type="button" className="btn btn-sm btn-icon" style={{ flex: "none" }} aria-expanded={!folded.has(s.id)}
              aria-label={`${folded.has(s.id) ? "Show" : "Hide"} the child steps of ${s.name}`}
              onClick={(event) => {
                event.stopPropagation();
                setFolded((prev) => { const next = new Set(prev); if (next.has(s.id)) next.delete(s.id); else next.add(s.id); return next; });
              }}
            >
              {folded.has(s.id) ? <ChevronRight aria-hidden="true" /> : <ChevronDown aria-hidden="true" />}
            </button>
          ) : null}
          <span className="stack" style={{ gap: "var(--space-1)", minWidth: 0, flex: "1 1 0" }}>
            <CellText lines={2}>{s.name}</CellText>
            <BadgeList>
              {s.id === highlightStepId && <Badge tone="accent">Selected step</Badge>}
              {s.has_children && <Badge tone="muted">{`${siblingsOf(content, s.id).length} child ${siblingsOf(content, s.id).length === 1 ? "step" : "steps"}`}</Badge>}
            </BadgeList>
          </span>
        </span>
      ),
    },
    { key: "type", label: "Type", sortable: true, optional: true, render: (s) => STEP_TYPE_LABEL[s.step_type] },
    {
      key: "pool", label: "Pool", sortable: true, optional: true, minWidth: "6rem",
      render: (s) => <CellText lines={2}><span className={s.lane_id === null ? "text-muted" : undefined}>{s.pool_name ?? "—"}</span></CellText>,
    },
    {
      key: "lane", label: "Lane", sortable: true, optional: true, minWidth: "6rem",
      render: (s) => <CellText lines={2}><span className={s.lane_id === null ? "text-muted" : undefined}>{s.lane_name ?? "—"}</span></CellText>,
    },
    {
      key: "stage", label: "Stage", sortable: true, optional: true, defaultHidden: true, minWidth: "6rem",
      render: (s) => <CellText lines={2}><span className={s.stage_id === null ? "text-muted" : undefined}>{s.stage_name ?? "—"}</span></CellText>,
    },
    {
      key: "calls", label: "Calls", sortable: true, optional: true, minWidth: "8rem",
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
  const shown = useOptionalColumns("workflow_outline", columns);

  const opened = content.steps.find((s) => s.id === openStepId);
  const flowText = (source: string, target: string, kind: string, label: string) =>
    [`${nameOf(source)} → ${nameOf(target)}`, kind === "sequence" ? "" : FLOW_KIND_LABEL[kind as keyof typeof FLOW_KIND_LABEL], label].filter(Boolean).join(" · ");

  const flowMenu = (flow: Flow): ActionMenuItem[] => [
    { label: "Edit connection", onSelect: () => setDialog({ kind: "flow", flow }) },
    { label: "Delete connection", danger: true, onSelect: () => edit?.((c) => removeFlow(c, flow.id)) },
  ];

  const connections = (
    <HeadedSection
      title="Connections" context={context} help={WORKFLOW_HELP.connections}
      actions={editing && content.steps.length > 0 ? (
        <button type="button" className="btn btn-sm" onClick={() => setDialog({ kind: "flow" })}><Plus aria-hidden="true" /> New connection</button>
      ) : undefined}
    >
      {content.flows.length === 0 && content.implied_flows.length === 0 ? (
        <p className="text-muted" style={{ margin: 0 }}>No steps are connected yet.</p>
      ) : (
        <ul className="stack" style={{ gap: "var(--space-1)", margin: 0, padding: 0, listStyle: "none" }} aria-label="Connections">
          {content.flows.map((flow) => (
            <ItemRow
              as="li" key={flow.id} data-stress-row
              actions={editing ? <ActionMenu size="sm" triggerLabel={`Actions for connection ${nameOf(flow.source_step_id)} to ${nameOf(flow.target_step_id)}`} items={flowMenu(flow)} /> : undefined}
            >
              <CellText lines={2}>{flowText(flow.source_step_id, flow.target_step_id, flow.flow_kind, flow.label)}</CellText>
            </ItemRow>
          ))}
          {content.implied_flows.map((flow) => (
            <ItemRow
              as="li" key={`${flow.source_step_id}:${flow.target_step_id}`} data-stress-row
              actions={editing ? (
                <ActionMenu
                  size="sm" triggerLabel={`Actions for implied connection ${nameOf(flow.source_step_id)} to ${nameOf(flow.target_step_id)}`}
                  items={[{ label: "Make explicit", onSelect: () => edit?.((c) => addFlow(c, { source: flow.source_step_id, target: flow.target_step_id, kind: flow.flow_kind }).content) }]}
                />
              ) : undefined}
            >
              <span className="row" style={{ gap: "var(--space-2)", flexWrap: "nowrap", minWidth: 0 }}>
                <CellText lines={2}>{flowText(flow.source_step_id, flow.target_step_id, flow.flow_kind, "")}</CellText>
                <Badge tone="muted">Implied</Badge>
              </span>
            </ItemRow>
          ))}
        </ul>
      )}
    </HeadedSection>
  );

  const body = (
    <>
      <DirectoryTable
        ariaLabel="Steps"
        columns={shown.columns}
        rows={rows}
        sort={listSort.sort}
        onSort={listSort.onHeaderSort}
        rowKey={(s) => s.id}
        onRowClick={onOpenStep ? (s) => onOpenStep(s.id) : undefined}
        placements={projectId ? { projectId, artefactType: "workflow_step", rowId: (s) => s.id } : undefined}
        emptyState={<p className="text-muted">This workflow has no steps.</p>}
      />
      {(content.flows.length > 0 || content.implied_flows.length > 0 || editing) && connections}
      <UsedBySection usedBy={content.used_by} scope={scope} context={context} />
      {opened && onOpenStep && (
        <StepPanel
          step={opened} projectId={projectId && !isNew(opened.id) ? projectId : undefined} onClose={() => onOpenStep(null)}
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
          onCreated={(id) => { setDialog(null); onOpenStep?.(id); }} onCancel={() => setDialog(null)}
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
      {editing && dialog?.kind === "flow" && (
        <ConnectionDialog content={content} editor={editing.editor} initial={dialog.flow} from={dialog.from} onDone={() => setDialog(null)} onCancel={() => setDialog(null)} />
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
          {menu}
          {shown.chooser}
        </span>
      }
    >
      {body}
    </DetailCard>
  );
}
