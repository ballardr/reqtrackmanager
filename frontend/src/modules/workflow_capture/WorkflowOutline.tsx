/**
 * Module: modules/workflow_capture/WorkflowOutline
 *
 * One diagram of a workflow as a card: its steps in order, its lanes, on a service blueprint its stages, and the
 * connections between steps. This is the
 * written form of the diagram and, where the viewer may change it, its editor: everything is reached by keyboard through
 * buttons and menus, with no dragging.
 *
 * Responsibilities:
 * - Add, edit, reorder and delete steps, lanes, stages and connections, and rename, reorder or delete the diagram.
 * - Show what each step calls and which steps elsewhere call the diagram.
 * - Show each lane's actor; the lane's dialog chooses it.
 * - Open a step beside the page (`StepPanel`); mark the step an address names.
 * - Lead to the drawing of a BPMN diagram or the grid of a service blueprint, offer its files, and mark a step that is
 *   not on it.
 * - Convert a written diagram to BPMN.
 *
 * Design decisions:
 * - Steps are moved only while the table is in outline order: moving a row of a re-sorted table would not move it where
 *   it appears to go.
 * - Changing steps and changing the rest are separate permissions, so each set of controls follows its own.
 * - A BPMN diagram has no lanes here. A change made in its outline is drawn by the server.
 * - What a step calls is shown under its name: a column of its own would crowd the table for the few steps that call.
 * - A lane of a service blueprint moves only among the lanes of its area, which are always drawn in area order.
 * - Every change reloads the workflow, which carries the new versions the next change quotes.
 *
 * External dependencies: the module's API, `DirectoryTable`, `useCommitQuickLinks`, `useCommitTags`.
 */
import { Plus } from "lucide-react";
import { useEffect, useRef, useState } from "react";
import { Link } from "react-router-dom";

import type { CollectedLink } from "../../api/artefactLinks";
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
import { toErrorMessage, useToast } from "../../context/ToastContext";
import { useCommitQuickLinks } from "../../hooks/useCommitQuickLinks";
import { useCommitTags } from "../../hooks/useCommitTags";
import { useListSort } from "../../hooks/useListSort";
import { useOptionalColumns } from "../../hooks/useOptionalColumns";
import { markdownPlainText } from "../../utils/markdownPlain";
import { sortRows } from "../../utils/sortRows";
import { exportItems, type ExportFormat } from "./bpmnExport";
import { CallLink, UsedBySection } from "./CallParts";
import { ConvertDiagramModal } from "./DiagramInterchange";
import { useWorkflowCode } from "./useWorkflowCode";
import { ActorLink } from "./ActorParts";
import type { WorkflowApi, WorkflowScope } from "./api";
import { WORKFLOW_HELP } from "./help";
import { DiagramFormModal, FlowFormModal, LaneFormModal, StageFormModal } from "./OutlineForms";
import { StepFormModal } from "./StepFormModal";
import { StepPanel } from "./StepPanel";
import {
  BLUEPRINT_AREA_LABEL, DIAGRAM_KIND_LABEL, FLOW_KIND_LABEL, LANE_KIND_LABEL, STEP_TYPE_LABEL, codeRecord, type Diagram,
  type Flow, type FlowValues, type Lane, type LaneValues, type Stage, type Step, type StepValues,
} from "./types";
import { useConfirmedDelete } from "./useConfirmedDelete";

const STEP_SORT_KEYS = ["order", "code", "name", "type", "lane", "stage", "description"] as const;

const stepSortValues = {
  order: (s: Step) => s.position,
  code: (s: Step) => s.unique_code,
  name: (s: Step) => s.name,
  type: (s: Step) => STEP_TYPE_LABEL[s.step_type],
  lane: (s: Step) => s.lane_name,
  stage: (s: Step) => s.stage_name,
  description: (s: Step) => markdownPlainText(s.description),
};

/** What the viewer may change in a diagram, and the means to change it. */
export interface OutlineEditing {
  client: WorkflowApi;
  scope: WorkflowScope;
  workflowId: string;
  /** May change diagrams, lanes and connections. */
  structure: boolean;
  /** May change steps. */
  steps: boolean;
  /** Reloads the workflow after a change. */
  onChanged: () => void;
}

type Dialog =
  | { kind: "diagram" }
  | { kind: "convert" }
  | { kind: "step"; step?: Step; position?: number }
  | { kind: "lane"; lane?: Lane }
  | { kind: "stage"; stage?: Stage }
  | { kind: "flow"; flow?: Flow; fromStepId?: string };

/**
 * @param diagram The diagram with its lanes, steps and flows.
 * @param diagramCount How many diagrams the workflow has, which decides whether this one can be moved.
 * @param projectId The project the page is in; omit on the organisation's pages.
 * @param editing What the viewer may change; omit for a read-only outline.
 * @param highlightStepId A step to mark and bring into view, if it is in this diagram.
 * @param highlighted Brings this diagram into view: the address names it.
 * @param scope The project or organisation the page is in, for the links to and from other diagrams.
 * @param openStepId A step to show beside the page, if it is in this diagram.
 * @param onOpenStep Opens a step beside the page, or closes it with `null`.
 * @param drawingPath The address of the diagram's editor, for a BPMN diagram or a service blueprint.
 * @param onExport Downloads a file of such a diagram; omit where none can be made.
 */
export function WorkflowOutline({
  diagram, diagramCount = 1, projectId, scope: pageScope, editing, highlightStepId, highlighted, openStepId, onOpenStep,
  drawingPath, onExport,
}: {
  diagram: Diagram;
  diagramCount?: number;
  projectId?: string;
  scope: WorkflowScope;
  editing?: OutlineEditing;
  highlightStepId?: string | null;
  highlighted?: boolean;
  openStepId?: string | null;
  onOpenStep?: (stepId: string | null) => void;
  drawingPath?: string;
  onExport?: (format: ExportFormat) => void;
}) {
  const drawn = diagram.kind === "bpmn";
  const blueprint = diagram.kind === "service_blueprint";
  const pictured = drawn || blueprint;
  const listSort = useListSort("workflow_outline", STEP_SORT_KEYS, "order", true);
  const marked = useRef<HTMLSpanElement>(null);
  const top = useRef<HTMLSpanElement>(null);
  const [dialog, setDialog] = useState<Dialog | null>(null);
  const [error, setError] = useState<string | null>(null);
  const { showToast } = useToast();
  const organizationId = diagram.steps[0]?.organization_id;
  const remove = useConfirmedDelete(editing?.scope.kind === "org" ? editing.scope.organizationId : null);
  const code = useWorkflowCode(organizationId);
  const commitQuickLinks = useCommitQuickLinks(projectId ?? "", "workflow_step");
  const commitTags = useCommitTags(projectId ?? "", "workflow_step");

  useEffect(() => {
    marked.current?.scrollIntoView({ block: "center" });
  }, [highlightStepId]);

  useEffect(() => {
    if (highlighted) top.current?.scrollIntoView({ block: "center" });
  }, [highlighted]);

  const structure = editing?.structure ?? false;
  const stepsEditable = editing?.steps ?? false;
  const inOrder = listSort.sort.key === "order" && listSort.sort.direction === "asc";
  const ordered = [...diagram.steps].sort((a, b) => a.position - b.position);
  const names = new Map(diagram.steps.map((s) => [s.id, s.name]));
  const open = (next: Dialog) => {
    setError(null);
    setDialog(next);
  };

  /** Saves what a dialog holds, keeping it open with the server's message when it is refused. */
  async function save(change: () => Promise<unknown>, done: string) {
    setError(null);
    try {
      await change();
    } catch (err) {
      setError(toErrorMessage(err, "The change could not be saved."));
      return;
    }
    setDialog(null);
    showToast(done);
    editing?.onChanged();
  }

  /** A change made at once from a menu: the new order on screen is the confirmation. */
  async function apply(change: () => Promise<unknown>) {
    try {
      await change();
    } catch (err) {
      showToast(toErrorMessage(err, "The change could not be saved."), "error");
    }
    editing?.onChanged();
  }

  async function saveStep(current: OutlineEditing, step: Step | undefined, position: number | undefined, values: StepValues, links: CollectedLink[], tags: string[]) {
    await save(async () => {
      if (step) {
        await current.client.updateStep(current.scope, step.id, step.row_version, values);
        return;
      }
      const created = await current.client.addStep(current.scope, current.workflowId, diagram.id, values, position);
      if (projectId) {
        await commitQuickLinks(created.id, links);
        await commitTags(created.id, tags);
      }
    }, step ? "Step saved." : "Step added.");
  }

  function stepMenu(current: OutlineEditing, step: Step): ActionMenuItem[] {
    const items: ActionMenuItem[] = [];
    const index = ordered.findIndex((s) => s.id === step.id);
    const move = (position: number) => void apply(
      () => current.client.updateStep(current.scope, step.id, step.row_version, { position }),
    );
    if (stepsEditable) {
      items.push({ label: "Edit step", onSelect: () => open({ kind: "step", step }) });
      items.push({ label: "Insert step below", onSelect: () => open({ kind: "step", position: index + 1 }) });
      if (inOrder && index > 0) items.push({ label: "Move up", onSelect: () => move(index - 1) });
      if (inOrder && index < ordered.length - 1) items.push({ label: "Move down", onSelect: () => move(index + 1) });
    }
    if (structure) items.push({ label: "Connect from this step", onSelect: () => open({ kind: "flow", fromStepId: step.id }) });
    if (stepsEditable) {
      items.push({
        label: "Delete step", danger: true,
        onSelect: () => remove.ask({
          title: "Delete this step?", confirmLabel: "Delete step", done: "Step deleted.",
          message: `${code(step.unique_code)} and its connections are removed. Its code is not used again.`,
          run: (deleteLinks) => current.client.removeStep(current.scope, step.id, deleteLinks),
          after: current.onChanged,
        }),
      });
    }
    return items;
  }

  const columns: DirectoryColumn<Step>[] = [
    { key: "code", label: "Code", sortable: true, render: (s) => <ScopedRecordCode record={codeRecord(s)} /> },
    { key: "order", label: "Order", sortable: true, render: (s) => s.position + 1 },
    {
      key: "name", label: "Name", sortable: true,
      render: (s) => (
        <span ref={s.id === highlightStepId ? marked : undefined} className="stack" style={{ gap: "var(--space-1)" }}>
          <CellText lines={2}>{s.name}</CellText>
          {s.call && (
            <span style={{ minWidth: 0 }}>
              <span className="text-muted">Calls </span>
              <CallLink call={s.call} scope={pageScope} from={diagram.workflow_id} />
            </span>
          )}
          <BadgeList>
            {s.id === highlightStepId && <Badge tone="accent">Selected step</Badge>}
            {drawn && !s.diagram_element_id && <Badge tone="warning">Not on the diagram</Badge>}
            {blueprint && (!s.lane_id || !s.stage_id) && <Badge tone="warning">Not on the grid</Badge>}
          </BadgeList>
        </span>
      ),
    },
    { key: "type", label: "Type", sortable: true, optional: true, render: (s) => STEP_TYPE_LABEL[s.step_type] },
    {
      key: "lane", label: "Lane", sortable: true, optional: true, minWidth: "6rem",
      render: (s) => <CellText lines={2}>{s.lane_name ?? "—"}</CellText>,
    },
    ...(blueprint ? [{
      key: "stage", label: "Stage", sortable: true, optional: true, minWidth: "6rem",
      render: (s: Step) => <CellText lines={2}>{s.stage_name ?? "—"}</CellText>,
    }] : []),
    {
      key: "description", label: "Description", sortable: true, optional: true,
      render: (s) => (s.description ? <MarkdownSummary text={s.description} lines={2} /> : "—"),
    },
    ...(editing && (structure || stepsEditable) ? [{
      key: "actions", label: "", fixedWidth: "4rem",
      render: (s: Step) => <ActionMenu size="sm" triggerLabel={`Actions for ${code(s.unique_code)}`} items={stepMenu(editing, s)} />,
    }] : []),
  ];
  const shown = useOptionalColumns("workflow_outline", columns);

  const diagramMenu: ActionMenuItem[] = [];
  const files = pictured && onExport
    ? exportItems(onExport, undefined, "Export", drawn ? ["bpmn", "svg", "png"] : ["svg", "png"]) : [];
  if (editing && structure) {
    const { client, scope, workflowId } = editing;
    const change = (changes: { position?: number; is_primary?: boolean }) =>
      void apply(() => client.updateDiagram(scope, workflowId, diagram.id, diagram.row_version, changes));
    diagramMenu.push({ label: "Edit diagram", onSelect: () => open({ kind: "diagram" }) });
    if (!diagram.is_primary) diagramMenu.push({ label: "Make primary", onSelect: () => change({ is_primary: true }) });
    if (diagram.position > 0) diagramMenu.push({ label: "Move diagram up", onSelect: () => change({ position: diagram.position - 1 }) });
    if (diagram.position < diagramCount - 1) {
      diagramMenu.push({ label: "Move diagram down", onSelect: () => change({ position: diagram.position + 1 }) });
    }
    // A conversion changes steps as well as the diagram.
    if (diagram.kind === "written" && stepsEditable) diagramMenu.push({ label: "Convert to BPMN", onSelect: () => open({ kind: "convert" }) });
    diagramMenu.push(...files, {
      label: "Delete diagram", danger: true,
      onSelect: () => remove.ask({
        title: "Delete this diagram?", confirmLabel: "Delete diagram", done: "Diagram deleted.",
        message: `The diagram "${diagram.name}" is removed with its steps, lanes${blueprint ? ", stages" : ""} and connections.`,
        run: (deleteLinks) => client.removeDiagram(scope, workflowId, diagram.id, deleteLinks),
        after: editing.onChanged,
      }),
    });
  } else {
    diagramMenu.push(...files);
  }

  function laneMenu(current: OutlineEditing, lane: Lane, index: number): ActionMenuItem[] {
    const { client, scope, workflowId, onChanged } = current;
    const move = (position: number) => void apply(() => client.updateLane(scope, workflowId, diagram.id, lane.id, { position }));
    const items: ActionMenuItem[] = [{ label: "Edit lane", onSelect: () => open({ kind: "lane", lane }) }];
    const beside = (at: number) => diagram.lanes[at] !== undefined && (!blueprint || diagram.lanes[at].area === lane.area);
    if (beside(index - 1)) items.push({ label: "Move up", onSelect: () => move(index - 1) });
    if (beside(index + 1)) items.push({ label: "Move down", onSelect: () => move(index + 1) });
    items.push({
      label: "Delete lane", danger: true,
      onSelect: () => remove.ask({
        title: "Delete this lane?", confirmLabel: "Delete lane", done: "Lane deleted.",
        message: `The lane "${lane.name}" is removed. Its steps stay, in no lane.`,
        run: () => client.removeLane(scope, workflowId, diagram.id, lane.id),
        after: onChanged,
      }),
    });
    return items;
  }

  function stageMenu(current: OutlineEditing, stage: Stage, index: number): ActionMenuItem[] {
    const { client, scope, workflowId, onChanged } = current;
    const move = (position: number) => void apply(() => client.updateStage(scope, workflowId, diagram.id, stage.id, { position }));
    const items: ActionMenuItem[] = [{ label: "Edit stage", onSelect: () => open({ kind: "stage", stage }) }];
    if (index > 0) items.push({ label: "Move left", onSelect: () => move(index - 1) });
    if (index < diagram.stages.length - 1) items.push({ label: "Move right", onSelect: () => move(index + 1) });
    items.push({
      label: "Delete stage", danger: true,
      onSelect: () => remove.ask({
        title: "Delete this stage?", confirmLabel: "Delete stage", done: "Stage deleted.",
        message: `The stage "${stage.name}" is removed. Its steps stay, off the grid.`,
        run: () => client.removeStage(scope, workflowId, diagram.id, stage.id),
        after: onChanged,
      }),
    });
    return items;
  }

  function flowMenu(current: OutlineEditing, flow: Flow): ActionMenuItem[] {
    const { client, scope, workflowId, onChanged } = current;
    return [
      { label: "Edit connection", onSelect: () => open({ kind: "flow", flow }) },
      {
        label: "Delete connection", danger: true,
        onSelect: () => remove.ask({
          title: "Delete this connection?", confirmLabel: "Delete connection", done: "Connection deleted.",
          message: "The connection is removed. Both steps stay.",
          run: () => client.removeFlow(scope, workflowId, diagram.id, flow.id),
          after: onChanged,
        }),
      },
    ];
  }

  const opened = diagram.steps.find((s) => s.id === openStepId);

  function dialogs(current: OutlineEditing, shownDialog: Dialog) {
    const { client, scope, workflowId } = current;
    const cancel = () => setDialog(null);
    if (shownDialog.kind === "diagram") {
      return (
        <DiagramFormModal
          initial={diagram} error={error} onCancel={cancel}
          onSave={(name, isPrimary) => void save(
            () => client.updateDiagram(scope, workflowId, diagram.id, diagram.row_version, { name, is_primary: isPrimary }),
            "Diagram saved.",
          )}
        />
      );
    }
    if (shownDialog.kind === "convert") {
      return (
        <ConvertDiagramModal
          client={client} scope={scope} workflowId={workflowId} diagram={diagram} onClose={cancel}
          onConverted={() => {
            setDialog(null);
            showToast("Diagram converted to BPMN.");
            current.onChanged();
          }}
        />
      );
    }
    if (shownDialog.kind === "step") {
      const { step, position } = shownDialog;
      return (
        <StepFormModal
          diagram={diagram} projectId={projectId} initial={step} calls={{ client, scope, workflowId }} error={error}
          onCancel={cancel}
          onSave={(values, links, tags) => void saveStep(current, step, position, values, links, tags)}
        />
      );
    }
    if (shownDialog.kind === "lane") {
      const { lane } = shownDialog;
      return (
        <LaneFormModal
          initial={lane} blueprint={blueprint} actors={{ client, scope, workflowId }} error={error} onCancel={cancel}
          onSave={(values: LaneValues, actor) => void save(
            async () => {
              const stored = lane
                ? await client.updateLane(scope, workflowId, diagram.id, lane.id, values)
                : await client.addLane(scope, workflowId, diagram.id, values);
              if (actor !== undefined) await client.setLaneActor(scope, workflowId, diagram.id, stored.id, actor);
            },
            lane ? "Lane saved." : "Lane added.",
          )}
        />
      );
    }
    if (shownDialog.kind === "stage") {
      const { stage } = shownDialog;
      return (
        <StageFormModal
          initial={stage} error={error} onCancel={cancel}
          onSave={(name) => void save(
            () => (stage
              ? client.updateStage(scope, workflowId, diagram.id, stage.id, { name })
              : client.addStage(scope, workflowId, diagram.id, name)),
            stage ? "Stage saved." : "Stage added.",
          )}
        />
      );
    }
    const { flow, fromStepId } = shownDialog;
    return (
      <FlowFormModal
        diagram={diagram} initial={flow} fromStepId={fromStepId} error={error} onCancel={cancel}
        onSave={(values: FlowValues) => void save(
          () => (flow
            ? client.updateFlow(scope, workflowId, diagram.id, flow.id, values)
            : client.addFlow(scope, workflowId, diagram.id, values)),
          flow ? "Connection saved." : "Connection added.",
        )}
      />
    );
  }

  const addButton = (label: string, next: Dialog) => (
    <button type="button" className="btn btn-sm" onClick={() => open(next)}>
      <Plus aria-hidden="true" /> {label}
    </button>
  );

  return (
    <DetailCard
      heading={diagram.name}
      help={drawn ? WORKFLOW_HELP.bpmnDiagramOutline : blueprint ? WORKFLOW_HELP.blueprintDiagramOutline : WORKFLOW_HELP.outline}
      action={
        <span className="row" style={{ gap: "var(--space-2)", alignItems: "center", flexWrap: "wrap" }}>
          <Badge tone="muted">{DIAGRAM_KIND_LABEL[diagram.kind]}</Badge>
          {diagram.is_primary && diagramCount > 1 && <Badge tone="muted">Primary</Badge>}
          {pictured && drawingPath && <Link className="btn" to={drawingPath}>Open diagram</Link>}
          {stepsEditable && (
            <button type="button" className="btn" onClick={() => open({ kind: "step" })}>
              <Plus aria-hidden="true" /> New step
            </button>
          )}
          {diagramMenu.length > 0 && <ActionMenu triggerLabel={`Diagram actions for ${diagram.name}`} items={diagramMenu} />}
          {shown.chooser}
        </span>
      }
    >
      <span ref={top} />
      <DirectoryTable
        ariaLabel={`Steps of ${diagram.name}`}
        columns={shown.columns}
        rows={sortRows(diagram.steps, listSort.sort, stepSortValues)}
        sort={listSort.sort}
        onSort={listSort.onHeaderSort}
        rowKey={(s) => s.id}
        onRowClick={onOpenStep ? (s) => onOpenStep(s.id) : undefined}
        placements={projectId ? { projectId, artefactType: "workflow_step", rowId: (s) => s.id } : undefined}
        emptyState={<p className="text-muted">This diagram has no steps.</p>}
      />
      {(diagram.lanes.length > 0 || (structure && !drawn)) && (
        <HeadedSection title="Lanes" context={`of ${diagram.name}`} help={blueprint ? WORKFLOW_HELP.blueprintArea : WORKFLOW_HELP.stepLane} actions={structure ? addButton("New lane", { kind: "lane" }) : undefined}>
          {diagram.lanes.length === 0 ? (
            <p className="text-muted" style={{ margin: 0 }}>This diagram has no lanes.</p>
          ) : (
            <ul className="stack" style={{ gap: "var(--space-1)", margin: 0, padding: 0, listStyle: "none" }} aria-label={`Lanes of ${diagram.name}`}>
              {diagram.lanes.map((lane, index) => (
                <ItemRow
                  as="li" key={lane.id} data-stress-row
                  actions={editing && structure
                    ? <ActionMenu size="sm" triggerLabel={`Actions for lane ${lane.name}`} items={laneMenu(editing, lane, index)} />
                    : undefined}
                >
                  <CellText lines={2}>{`${lane.name} · ${lane.area ? BLUEPRINT_AREA_LABEL[lane.area] : LANE_KIND_LABEL[lane.kind]}`}</CellText>
                  {lane.actor && <ActorLink actor={lane.actor} scope={pageScope} />}
                </ItemRow>
              ))}
            </ul>
          )}
        </HeadedSection>
      )}
      {blueprint && (diagram.stages.length > 0 || structure) && (
        <HeadedSection title="Stages" context={`of ${diagram.name}`} help={WORKFLOW_HELP.blueprintStepStage} actions={structure ? addButton("New stage", { kind: "stage" }) : undefined}>
          {diagram.stages.length === 0 ? (
            <p className="text-muted" style={{ margin: 0 }}>This diagram has no stages.</p>
          ) : (
            <ul className="stack" style={{ gap: "var(--space-1)", margin: 0, padding: 0, listStyle: "none" }} aria-label={`Stages of ${diagram.name}`}>
              {diagram.stages.map((stage, index) => (
                <ItemRow
                  as="li" key={stage.id} data-stress-row
                  actions={editing && structure
                    ? <ActionMenu size="sm" triggerLabel={`Actions for stage ${stage.name}`} items={stageMenu(editing, stage, index)} />
                    : undefined}
                >
                  <CellText lines={2}>{stage.name}</CellText>
                </ItemRow>
              ))}
            </ul>
          )}
        </HeadedSection>
      )}
      {(diagram.flows.length > 0 || (structure && diagram.steps.length > 0)) && (
        <HeadedSection title="Connections" context={`of ${diagram.name}`} actions={structure ? addButton("New connection", { kind: "flow" }) : undefined}>
          {diagram.flows.length === 0 ? (
            <p className="text-muted" style={{ margin: 0 }}>No steps are connected yet.</p>
          ) : (
            <ul className="stack" style={{ gap: "var(--space-1)", margin: 0, padding: 0, listStyle: "none" }} aria-label={`Connections of ${diagram.name}`}>
              {diagram.flows.map((flow) => {
                const ends = `${names.get(flow.source_step_id) ?? ""} → ${names.get(flow.target_step_id) ?? ""}`;
                const text = [ends, flow.flow_kind === "sequence" ? "" : FLOW_KIND_LABEL[flow.flow_kind], flow.label]
                  .filter(Boolean).join(" · ");
                return (
                  <ItemRow
                    as="li" key={flow.id} data-stress-row
                    actions={editing && structure
                      ? <ActionMenu size="sm" triggerLabel={`Actions for connection ${ends}`} items={flowMenu(editing, flow)} />
                      : undefined}
                  >
                    <CellText lines={2}>{text}</CellText>
                  </ItemRow>
                );
              })}
            </ul>
          )}
        </HeadedSection>
      )}
      <UsedBySection usedBy={diagram.used_by} scope={pageScope} diagramName={diagram.name} />
      {opened && onOpenStep && (
        <StepPanel
          step={opened} projectId={projectId} onClose={() => onOpenStep(null)}
          onEdit={editing && stepsEditable ? () => open({ kind: "step", step: opened }) : undefined}
        />
      )}
      {editing && dialog && dialogs(editing, dialog)}
      {remove.dialog}
    </DetailCard>
  );
}
