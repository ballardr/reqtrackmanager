/**
 * Module: modules/workflow_capture/WorkflowStructure
 *
 * The lists a workflow keeps that its steps are placed by: pools and the lanes in them, the areas of a service blueprint
 * and its stages. Each list is edited in place; a name typed on a step that is not in a list is added to it, and a
 * name changed here changes it on every step.
 *
 * Responsibilities:
 * - Add, rename, reorder and delete pools, lanes, areas and stages in the edited content (`contentModel`).
 * - Set a lane's area and actor, an area's line and its name, and a lane's pool, in a panel that opens under the row.
 * - Offer the five standard areas.
 *
 * Design decisions:
 * - Every change is an undo step of the editor and is stored by its save, like a change made to a step.
 * - Deleting a pool deletes its lanes; steps set in a deleted pool, lane or stage continue from the step above.
 * - A read-only viewer sees the lists as text.
 *
 * External dependencies: `contentModel`, `CreatableSelect`, `ActorParts`.
 */
import { Plus } from "lucide-react";
import { useState, type ReactNode } from "react";

import { ActionMenu, type ActionMenuItem } from "../../components/ActionMenu";
import { CellText } from "../../components/CellText";
import { CheckboxField, InlineTextInput } from "../../components/FormFields";
import { CreatableSelect } from "../../components/CreatableSelect";
import { FormGrid, FormGridFull } from "../../components/FormGrid";
import { HeadedSection } from "../../components/HeadedSection";
import { ItemRow } from "../../components/ItemRow";
import { LabeledSelect } from "../../components/LabeledSelect";
import { useToast } from "../../context/ToastContext";
import { ActorLink, ActorSelect } from "./ActorParts";
import { actorChoiceOf } from "./actorChoice";
import type { WorkflowApi, WorkflowScope } from "./api";
import { CommitField } from "./CommitFields";
import {
  addArea, addLane, addStage, addStandardAreas, freeName, laneNameProblem, LIMITS, moveArea, moveLane, moveStage, removeArea,
  removeLane, removeStage, setLaneActor, updateArea, updateLane, updateStage,
} from "./contentModel";
import { WORKFLOW_HELP } from "./help";
import type { Area, Lane, Stage, WorkflowContent } from "./types";
import type { WorkflowEditor } from "./useWorkflowEditor";

const byPosition = <T extends { position: number }>(items: readonly T[]): T[] => [...items].sort((a, b) => a.position - b.position);

/** The text in a row, or its name field where the viewer may change it. */
function RowName({
  label, value, editable, onCommit,
}: { label: string; value: string; editable: boolean; onCommit: (value: string) => void }) {
  if (!editable) return <CellText lines={2}>{value}</CellText>;
  return (
    <span style={{ flex: "1 1 0", minWidth: 0 }}>
      <InlineTextInput
        ariaLabel={label} value={value} commitOnBlur
        onChange={(next) => { if (next.trim()) onCommit(next.trim()); }}
      />
    </span>
  );
}

/**
 * @param content The edited content.
 * @param editor The editor whose content is changed.
 * @param editable Whether the viewer may change the lists.
 * @param client The module's API.
 * @param scope The project or organisation the page is in.
 * @param workflowId The workflow.
 * @param show Which lists to draw: the BPMN view has no areas or stages.
 * @param initialOpen The pool, lane or area whose details are open first.
 * @param context Words only a screen reader hears, telling these lists from those of another workflow ("of WFL-001").
 */
export function WorkflowStructure({
  content, editor, editable, client, scope, workflowId, show = { areas: true, stages: true }, initialOpen = null, context,
}: {
  content: WorkflowContent;
  editor: Pick<WorkflowEditor, "edit">;
  editable: boolean;
  client: WorkflowApi;
  scope: WorkflowScope;
  workflowId: string;
  show?: { areas: boolean; stages: boolean };
  initialOpen?: string | null;
  context?: string;
}) {
  const { showToast } = useToast();
  const [open, setOpen] = useState<string | null>(initialOpen);
  const pools = byPosition(content.lanes.filter((l) => l.kind === "pool"));
  const looseLanes = byPosition(content.lanes.filter((l) => l.kind === "lane" && l.pool_id === null));
  const lanesOf = (pool: Lane) => byPosition(content.lanes.filter((l) => l.pool_id === pool.id));
  const areas = byPosition(content.areas);
  const stages = byPosition(content.stages);
  const edit = (change: (c: WorkflowContent) => WorkflowContent) => editor.edit(change);

  const rename = (lane: Lane, name: string) => {
    const problem = laneNameProblem(content, name, lane.kind, lane.pool_id, lane.id);
    if (problem) showToast(problem, "error");
    else edit((c) => updateLane(c, lane.id, { name }));
  };
  const newPool = () => {
    let id = "";
    edit((c) => { const made = addLane(c, { name: freeName(c.lanes.filter((l) => l.kind === "pool").map((l) => l.name), "Pool"), kind: "pool" }); id = made.id; return made.content; });
    setOpen(id);
  };
  const newLane = (pool: Lane) => {
    let id = "";
    edit((c) => {
      const made = addLane(c, { name: freeName(c.lanes.filter((l) => l.pool_id === pool.id).map((l) => l.name), "Lane"), kind: "lane", pool_id: pool.id });
      id = made.id;
      return made.content;
    });
    setOpen(id);
  };
  const newLooseLane = () => {
    let id = "";
    edit((c) => {
      const made = addLane(c, { name: freeName(c.lanes.filter((l) => l.kind === "lane" && l.pool_id === null).map((l) => l.name), "Lane"), kind: "lane" });
      id = made.id;
      return made.content;
    });
    setOpen(id);
  };
  const laneMenu = (lane: Lane): ActionMenuItem[] => [
    { label: open === lane.id ? "Close details" : "Edit details", onSelect: () => setOpen(open === lane.id ? null : lane.id) },
    ...(lane.kind === "pool" ? [{ label: "Add lane", onSelect: () => newLane(lane) }] : []),
    { label: "Move up", onSelect: () => edit((c) => moveLane(c, lane.id, -1)) },
    { label: "Move down", onSelect: () => edit((c) => moveLane(c, lane.id, 1)) },
    {
      label: lane.kind === "pool" ? "Delete pool" : "Delete lane", danger: true,
      onSelect: () => edit((c) => removeLane(c, lane.id)),
    },
  ];
  const laneDetails = (lane: Lane) => (
    <FormGrid minColumn="14rem">
      {lane.kind === "lane" && (
        <>
          <LabeledSelect
            label="Pool" help={WORKFLOW_HELP.lanePool} placeholder={null} value={lane.pool_id ?? ""}
            options={pools.map((p) => ({ value: p.id, label: p.name }))}
            onChange={(value) => {
              const problem = laneNameProblem(content, lane.name, "lane", value, lane.id);
              if (problem) showToast(problem, "error");
              else edit((c) => updateLane(c, lane.id, { pool_id: value }));
            }}
          />
          {show.areas && (
            <CreatableSelect
              label="Area" help={WORKFLOW_HELP.laneArea} value={lane.area_id ?? ""} clearLabel="No area"
              options={areas.map((a) => ({ value: a.id, label: a.name }))}
              onChange={(value) => edit((c) => updateLane(c, lane.id, { area_id: value || null }))}
              onCreate={(name) => edit((c) => {
                const made = addArea(c, { name, line_above: false, line_label: "" });
                return updateLane(made.content, lane.id, { area_id: made.id });
              })}
            />
          )}
        </>
      )}
      <FormGridFull>
        <ActorSelect
          client={client} scope={scope} workflowId={workflowId} current={lane.actor} value={actorChoiceOf(lane.actor)}
          onChange={(chosen, records) => {
            if (chosen === actorChoiceOf(lane.actor) || chosen === "unavailable") return;
            edit((c) => setLaneActor(c, lane.id, records.find((r) => actorChoiceOf(r) === chosen) ?? null));
          }}
        />
      </FormGridFull>
    </FormGrid>
  );
  const laneRow = (lane: Lane, indented: boolean) => (
    <li key={lane.id} className="stack" style={{ gap: "var(--space-1)", paddingInlineStart: indented ? "var(--space-4)" : undefined }}>
      <ItemRow
        as="div" data-stress-row
        actions={editable ? <ActionMenu size="sm" triggerLabel={`Actions for ${lane.kind} ${lane.name}`} items={laneMenu(lane)} /> : undefined}
      >
        <span className="row" style={{ gap: "var(--space-2)", flexWrap: "nowrap", minWidth: 0 }}>
          <RowName label={`${lane.kind === "pool" ? "Pool" : "Lane"} name`} value={lane.name} editable={editable} onCommit={(name) => rename(lane, name)} />
          {lane.actor && <span style={{ flex: "0 1 45%", minWidth: 0 }}><ActorLink actor={lane.actor} scope={scope} /></span>}
        </span>
      </ItemRow>
      {editable && open === lane.id && <div style={{ paddingInlineStart: "var(--space-4)" }}>{laneDetails(lane)}</div>}
    </li>
  );

  const areaMenu = (area: Area): ActionMenuItem[] => [
    { label: open === area.id ? "Close details" : "Edit details", onSelect: () => setOpen(open === area.id ? null : area.id) },
    { label: "Move up", onSelect: () => edit((c) => moveArea(c, area.id, -1)) },
    { label: "Move down", onSelect: () => edit((c) => moveArea(c, area.id, 1)) },
    { label: "Delete area", danger: true, onSelect: () => edit((c) => removeArea(c, area.id)) },
  ];
  const stageMenu = (stage: Stage): ActionMenuItem[] => [
    { label: "Move earlier", onSelect: () => edit((c) => moveStage(c, stage.id, -1)) },
    { label: "Move later", onSelect: () => edit((c) => moveStage(c, stage.id, 1)) },
    { label: "Delete stage", danger: true, onSelect: () => edit((c) => removeStage(c, stage.id)) },
  ];
  const add = (label: string, onClick: () => void, disabled = false) => (
    <button type="button" className="btn btn-sm" disabled={disabled} onClick={onClick}>
      <Plus aria-hidden="true" /> {label}
    </button>
  );
  const list = (label: string, children: ReactNode) => (
    <ul className="stack" style={{ gap: "var(--space-1)", margin: 0, padding: 0, listStyle: "none" }} aria-label={label}>{children}</ul>
  );

  return (
    <>
      <HeadedSection
        title="Pools and lanes" context={context} help={WORKFLOW_HELP.laneKind}
        actions={editable ? (
          <span className="row" style={{ gap: "var(--space-2)" }}>
            {add("New pool", newPool, content.lanes.length >= LIMITS.lanes)}
            {add("New lane", newLooseLane, content.lanes.length >= LIMITS.lanes)}
          </span>
        ) : undefined}
      >
        {pools.length === 0 && looseLanes.length === 0 ? <p className="text-muted" style={{ margin: 0 }}>This workflow has no pools or lanes.</p> : list(
          "Pools and lanes",
          [...looseLanes.map((lane) => laneRow(lane, false)), ...pools.flatMap((pool) => [laneRow(pool, false), ...lanesOf(pool).map((lane) => laneRow(lane, true))])],
        )}
      </HeadedSection>
      {show.areas && (
        <HeadedSection
          title="Areas" context={context} help={WORKFLOW_HELP.areas}
          actions={editable ? (
            <span className="row" style={{ gap: "var(--space-2)" }}>
              {add("New area", () => {
                let id = "";
                edit((c) => { const made = addArea(c, { name: freeName(c.areas.map((a) => a.name), "Area"), line_above: false, line_label: "" }); id = made.id; return made.content; });
                setOpen(id);
              }, areas.length >= LIMITS.areas)}
              <button type="button" className="btn btn-sm" onClick={() => edit(addStandardAreas)}>Use the standard areas</button>
            </span>
          ) : undefined}
        >
          {areas.length === 0 ? <p className="text-muted" style={{ margin: 0 }}>This workflow has no areas.</p> : list("Areas", areas.map((area) => (
            <li key={area.id} className="stack" style={{ gap: "var(--space-1)" }}>
              <ItemRow
                as="div" data-stress-row
                actions={editable ? <ActionMenu size="sm" triggerLabel={`Actions for area ${area.name}`} items={areaMenu(area)} /> : undefined}
              >
                <RowName label="Area name" value={area.name} editable={editable} onCommit={(name) => edit((c) => updateArea(c, area.id, { name }))} />
                {area.line_above && <span className="text-muted">{`Line above: ${area.line_label || "unnamed"}`}</span>}
              </ItemRow>
              {editable && open === area.id && (
                <div style={{ paddingInlineStart: "var(--space-4)" }}>
                  <FormGrid minColumn="14rem">
                    <CheckboxField
                      heading="Line above" label="Draw a line above this area" help={WORKFLOW_HELP.areaLine} checked={area.line_above}
                      onChange={(line_above) => edit((c) => updateArea(c, area.id, { line_above }))}
                    />
                    <CommitField label="Line name" help={WORKFLOW_HELP.areaLineName} value={area.line_label} onCommit={(line_label) => edit((c) => updateArea(c, area.id, { line_label }))} />
                  </FormGrid>
                </div>
              )}
            </li>
          )))}
        </HeadedSection>
      )}
      {show.stages && (
        <HeadedSection
          title="Stages" context={context} help={WORKFLOW_HELP.stages}
          actions={editable ? add("New stage", () => edit((c) => addStage(c, freeName(c.stages.map((s) => s.name), "Stage")).content), stages.length >= LIMITS.stages) : undefined}
        >
          {stages.length === 0 ? <p className="text-muted" style={{ margin: 0 }}>This workflow has no stages.</p> : list("Stages", stages.map((stage) => (
            <ItemRow
              as="li" key={stage.id} data-stress-row
              actions={editable ? <ActionMenu size="sm" triggerLabel={`Actions for stage ${stage.name}`} items={stageMenu(stage)} /> : undefined}
            >
              <RowName label="Stage name" value={stage.name} editable={editable} onCommit={(name) => edit((c) => updateStage(c, stage.id, name))} />
            </ItemRow>
          )))}
        </HeadedSection>
      )}
    </>
  );
}
