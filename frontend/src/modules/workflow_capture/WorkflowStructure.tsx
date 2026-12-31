/**
 * Module: modules/workflow_capture/WorkflowStructure
 *
 * The lists a workflow keeps that its steps are placed by: pools and the lanes in them, the areas of a service blueprint
 * and its stages. Each list is a table; a name typed on a step that is not in a list is added to it, and a name changed
 * here changes it on every step.
 *
 * Responsibilities:
 * - Add, rename, reorder and delete pools, lanes, areas and stages in the edited content (`contentModel`); each list is
 *   reordered through the shared `RowReorder` (a grip on each row), within its own group: pools among pools, the lanes of a
 *   pool among themselves, lanes of no pool among themselves, areas and stages each in their list.
 * - Edit a pool or lane on its own row: its name, a lane's pool and area, and the actor of either, with no settings to open.
 * - Edit an area on its one row: its name, whether a line is drawn above it and the line's label, with no settings to open.
 * - Let the person hide the Kind, Pool, Actor and Area columns of the pools and lanes (`useOptionalColumns`).
 * - Offer the five standard areas, from the Areas group's actions menu and from its empty state.
 * - Draw pools and lanes as a tree through the shared `TreeRow`: a lane under its pool, a pool that folds, a lane that
 *   belongs to no pool at the root.
 *
 * Design decisions:
 * - Every list is a `DirectoryTable`, so the columns line up down the rows at any width and the table stacks as cards on a
 *   narrow screen. The tree chevron (at the name) folds the lanes of a pool.
 * - A pool or lane is a two-line row: the name and kind stand outside, the Pool and Area controls are on the upper line and
 *   the Actor control, the widest, is on the lower line under Pool, so every control keeps a usable width. The Pool column
 *   is drawn only while the workflow has a pool, and a lane may be given no pool. The actor choices are loaded once for
 *   the table, not once per row.
 * - An area has no settings panel: its three values are controls in its own row, and the label is unavailable until a
 *   line is drawn (an unlabelled line is allowed, so the on/off is its own stored value).
 * - The columns have no sort: the order of pools, lanes, areas and stages is the person's own, changed with the grip.
 * - Each group has one Add control in its heading (a menu of Pool and Lane for the first); an addition is made at once with
 *   a free name that is selected for typing, because these lists are built by adding several in a row.
 * - The row's menu holds adding a lane to a pool and deleting the row; the row's own controls hold every other change.
 * - Every change is an undo step of the editor and is stored by its save, like a change made to a step.
 * - Deleting a pool deletes its lanes; steps set in a deleted pool, lane or stage continue from the step above.
 * - A read-only viewer sees the same tables as text, with no grip, control or menu.
 *
 * External dependencies: `contentModel`, `DirectoryTable`, `TreeRow`, `RowReorder`, `CreatableSelect`, `ActorParts`.
 */
import { useState, type ReactNode } from "react";

import { ActionMenu, type ActionMenuItem } from "../../components/ActionMenu";
import { CellText } from "../../components/CellText";
import { CreatableSelect } from "../../components/CreatableSelect";
import { InlineCheckbox, InlineTextInput } from "../../components/FormFields";
import { InlineSelect } from "../../components/LabeledSelect";
import { DirectoryTable, type DirectoryColumn } from "../../components/DirectoryTable";
import { HeadedSection } from "../../components/HeadedSection";
import { MenuButton } from "../../components/MenuButton";
import { ReorderGrip, RowReorder, type ReorderRow, type RowMove } from "../../components/RowReorder";
import { movableRows, type MoveRules } from "../../components/reorderSlots";
import { TreeRow } from "../../components/TreeRow";
import { treeGuides, type TreeGuide } from "../../components/treeGuides";
import { useToast } from "../../context/ToastContext";
import { useOptionalColumns } from "../../hooks/useOptionalColumns";
import { actorChoiceOf } from "./actorChoice";
import { ActorLink, ActorOpenLink, ActorSelect } from "./ActorParts";
import type { WorkflowApi, WorkflowScope } from "./api";
import {
  addArea, addAreaToLane, addLane, addStage, addStandardAreas, freeName, laneNameProblem, LIMITS, moveAreaTo, moveLaneTo, moveStageTo,
  removeArea, removeLane, removeStage, setLaneActor, STANDARD_AREAS, updateArea, updateLane, updateStage,
} from "./contentModel";
import { WORKFLOW_HELP } from "./help";
import { useActorOptions } from "./useActorOptions";
import type { Area, Lane, Stage, WorkflowContent } from "./types";
import type { WorkflowEditor } from "./useWorkflowEditor";

const byPosition = <T extends { position: number }>(items: readonly T[]): T[] => [...items].sort((a, b) => a.position - b.position);

/** The widest each table is drawn: pools and lanes hold the most columns, stages only a name. */
const POOLS_TABLE_WIDTH = "62rem";
const AREAS_TABLE_WIDTH = "44rem";
const STAGES_TABLE_WIDTH = "32rem";
/** The width of the column of the row's menu button and of the grip's column. */
const ACTIONS_WIDTH = "3.5rem";
const GRIP_WIDTH = "3rem";

/** A pool or lane as drawn: the row and how deep it sits. */
interface LaneRowData {
  lane: Lane;
  depth: number;
}

/**
 * The name column of a row: the text, or its name field where the viewer may change it.
 *
 * @param label The field's accessible name.
 * @param value The name.
 * @param editable Whether the viewer may change it.
 * @param onCommit Called with the trimmed new name.
 * @param selectOnMount Focus the field when it appears (a row just added).
 * @returns The field, as wide as its cell.
 */
function RowName({
  label, value, editable, onCommit, selectOnMount,
}: { label: string; value: string; editable: boolean; onCommit: (value: string) => void; selectOnMount?: boolean }) {
  return (
    <span style={{ display: "block", flex: "1 1 auto", minWidth: 0 }}>
      {editable ? (
        <InlineTextInput
          ariaLabel={label} value={value} commitOnBlur selectOnMount={selectOnMount}
          onChange={(next) => { if (next.trim()) onCommit(next.trim()); }}
        />
      ) : <CellText lines={2}>{value}</CellText>}
    </span>
  );
}

/** A value a column shows, or a dash where the row has none. */
const dash = <span className="text-muted">—</span>;
const orDash = (value: ReactNode) => (value ? <CellText lines={2}>{value}</CellText> : dash);

/** The grip's column, present while the viewer may reorder the list and at least one row has a place to go. */
const gripColumn = <Row,>(idOf: (row: Row) => string): DirectoryColumn<Row> => ({
  key: "reorder", label: "", fixedWidth: GRIP_WIDTH, alignTop: true, render: (row) => <ReorderGrip id={idOf(row)} />,
});

/**
 * The menu of a row, in one column at the row's end.
 *
 * @param noun What the row is ("lane Pilot"), for the accessible name.
 * @param items The menu's rows.
 */
function RowButtons({ noun, items }: { noun: string; items: ActionMenuItem[] }) {
  return (
    <span className="row" style={{ gap: "var(--space-1)", flexWrap: "nowrap", justifyContent: "flex-end" }}>
      <ActionMenu size="sm" triggerLabel={`Actions for ${noun}`} items={items} />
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
 * @param context Words only a screen reader hears, telling these lists from those of another workflow ("of WFL-001").
 */
export function WorkflowStructure({
  content, editor, editable, client, scope, workflowId, context,
}: {
  content: WorkflowContent;
  editor: Pick<WorkflowEditor, "edit">;
  editable: boolean;
  client: WorkflowApi;
  scope: WorkflowScope;
  workflowId: string;
  context?: string;
}) {
  const { showToast } = useToast();
  const [fresh, setFresh] = useState<string | null>(null);
  const [folded, setFolded] = useState<ReadonlySet<string>>(new Set());
  const pools = byPosition(content.lanes.filter((l) => l.kind === "pool"));
  const looseLanes = byPosition(content.lanes.filter((l) => l.kind === "lane" && l.pool_id === null));
  const lanesOf = (pool: Lane) => byPosition(content.lanes.filter((l) => l.pool_id === pool.id));
  const areas = byPosition(content.areas);
  const stages = byPosition(content.stages);
  const areaName = new Map(content.areas.map((a) => [a.id, a.name]));
  const actorOptions = useActorOptions(client, scope, workflowId, editable && content.lanes.length > 0);
  const edit = (change: (c: WorkflowContent) => WorkflowContent) => editor.edit(change);
  const toggle = (set: ReadonlySet<string>, id: string) => { const next = new Set(set); if (next.has(id)) next.delete(id); else next.add(id); return next; };

  const rename = (lane: Lane, name: string) => {
    const problem = laneNameProblem(content, name, lane.kind, lane.pool_id, lane.id);
    if (problem) showToast(problem, "error");
    else edit((c) => updateLane(c, lane.id, { name }));
  };
  const newPool = () => {
    let id = "";
    edit((c) => { const made = addLane(c, { name: freeName(c.lanes.filter((l) => l.kind === "pool").map((l) => l.name), "Pool"), kind: "pool" }); id = made.id; return made.content; });
    setFresh(id);
  };
  const newLane = (pool: Lane) => {
    let id = "";
    setFolded((prev) => { const next = new Set(prev); next.delete(pool.id); return next; });
    edit((c) => {
      const made = addLane(c, { name: freeName(c.lanes.filter((l) => l.pool_id === pool.id).map((l) => l.name), "Lane"), kind: "lane", pool_id: pool.id });
      id = made.id;
      return made.content;
    });
    setFresh(id);
  };
  const newLooseLane = () => {
    let id = "";
    edit((c) => {
      const made = addLane(c, { name: freeName(c.lanes.filter((l) => l.kind === "lane" && l.pool_id === null).map((l) => l.name), "Lane"), kind: "lane" });
      id = made.id;
      return made.content;
    });
    setFresh(id);
  };
  const laneMenu = (lane: Lane): ActionMenuItem[] => [
    ...(lane.kind === "pool" ? [{ label: "Add lane", onSelect: () => newLane(lane) }] : []),
    {
      label: lane.kind === "pool" ? "Delete pool" : "Delete lane", danger: true,
      onSelect: () => edit((c) => removeLane(c, lane.id)),
    },
  ];
  /** The pools and lanes in the order drawn: the lanes of no pool, then each pool with its lanes unless it is folded. */
  const treeRows: LaneRowData[] = [
    ...looseLanes.map((lane) => ({ lane, depth: 0 })),
    ...pools.flatMap((pool) => [{ lane: pool, depth: 0 }, ...(folded.has(pool.id) ? [] : lanesOf(pool).map((lane) => ({ lane, depth: 1 })))]),
  ];
  const guides = treeGuides(treeRows.map((row) => row.depth));
  const guidesOf = new Map<string, readonly TreeGuide[]>(treeRows.map((row, i) => [row.lane.id, guides[i]]));
  const branches = pools.some((pool) => lanesOf(pool).length > 0);
  const toggleFold = (id: string) => setFolded((prev) => toggle(prev, id));
  const laneById = new Map(content.lanes.map((l) => [l.id, l]));
  const laneRows: ReorderRow[] = treeRows.map(({ lane, depth }) => ({
    id: lane.id, parentId: lane.pool_id, depth, childCount: lane.kind === "pool" ? lanesOf(lane).length : 0, expanded: !folded.has(lane.id),
  }));
  /** A pool or lane lands only among its own group: the root holds the lanes of no pool, then the pools. */
  const laneLands = (moverId: string, parentId: string | null, position: number) => {
    const mover = laneById.get(moverId);
    if (!mover) return false;
    if (mover.kind === "pool") return parentId === null && position >= looseLanes.length;
    return parentId === mover.pool_id && (mover.pool_id !== null || position < looseLanes.length);
  };
  const orderedRows = (items: readonly { id: string }[]): ReorderRow[] =>
    items.map((item) => ({ id: item.id, parentId: null, depth: 0, childCount: 0, expanded: true }));
  const moveInList = (move: RowMove, apply: (c: WorkflowContent, id: string, position: number) => WorkflowContent, name: string, offset = 0) => {
    edit((c) => apply(c, move.id, move.position - offset));
    showToast(`Moved ${name}.`);
  };

  const orderedAreas = orderedRows(areas);
  const orderedStages = orderedRows(stages);
  /** Whether any row of `rows` has a place to go, under the rules its `RowReorder` is given. */
  const hasGrips = (rows: readonly ReorderRow[], rules: MoveRules) => editable && movableRows(rows, rules).size > 0;
  const laneRules: MoveRules = { allowSlot: laneLands };
  const flatRules: MoveRules = { nest: false };

  const allLaneColumns: DirectoryColumn<LaneRowData>[] = [
    ...(hasGrips(laneRows, laneRules) ? [gripColumn<LaneRowData>((row) => row.lane.id)] : []),
    {
      key: "name", label: "Name", minWidth: "8rem", alignTop: true,
      render: ({ lane, depth }) => {
        const children = lane.kind === "pool" ? lanesOf(lane).length : 0;
        const expanded = !folded.has(lane.id);
        return (
          <TreeRow
            align="field" depth={depth} guides={guidesOf.get(lane.id) ?? []} hasChildren={children > 0} expanded={expanded} name={lane.name}
            toggleLabel={`${expanded ? "Hide" : "Show"} the ${children} ${children === 1 ? "lane" : "lanes"} of pool ${lane.name}`}
            reserveToggle={branches} onToggle={() => toggleFold(lane.id)}
          >
            <RowName label={`${lane.kind === "pool" ? "Pool" : "Lane"} name`} value={lane.name} editable={editable} selectOnMount={fresh === lane.id} onCommit={(name) => rename(lane, name)} />
          </TreeRow>
        );
      },
    },
    { key: "kind", label: "Kind", fixedWidth: "4.5rem", alignTop: true, optional: true, render: ({ lane }) => (lane.kind === "pool" ? "Pool" : "Lane") },
    ...(pools.length > 0 ? [{
      key: "pool", label: "Pool", help: WORKFLOW_HELP.lanePool, minWidth: "10rem", optional: true, tier: { slot: 1, line: "upper" as const },
      render: ({ lane }: LaneRowData) => {
        if (lane.kind !== "lane") return dash;
        if (!editable) return orDash(lane.pool_id ? laneById.get(lane.pool_id)?.name : null);
        return (
          <InlineSelect
            ariaLabel={`Pool of lane ${lane.name}`} placeholder="No pool" value={lane.pool_id ?? ""} fixedWidth="100%"
            options={pools.map((p) => ({ value: p.id, label: p.name }))}
            onChange={(value) => {
              const problem = laneNameProblem(content, lane.name, "lane", value || null, lane.id);
              if (problem) showToast(problem, "error");
              else edit((c) => updateLane(c, lane.id, { pool_id: value || null }));
            }}
          />
        );
      },
    }] : []),
    {
      key: "actor", label: "Actor", help: WORKFLOW_HELP.laneActor, minWidth: "10rem", optional: true, tier: { slot: 1, line: "lower" },
      render: ({ lane }) => {
        if (!editable) return lane.actor ? <CellText lines={2}><ActorLink actor={lane.actor} scope={scope} /></CellText> : dash;
        return (
          <span className="row" style={{ gap: "var(--space-1)", flexWrap: "nowrap", alignItems: "center" }}>
            <span style={{ flex: "1 1 auto", minWidth: 0 }}>
              <ActorSelect
                client={client} scope={scope} workflowId={workflowId} current={lane.actor} value={actorChoiceOf(lane.actor)}
                inlineLabel={`Actor of ${lane.kind} ${lane.name}`} loaded={actorOptions}
                onChange={(chosen, records) => {
                  if (chosen === actorChoiceOf(lane.actor) || chosen === "unavailable") return;
                  edit((c) => setLaneActor(c, lane.id, records.find((r) => actorChoiceOf(r) === chosen) ?? null));
                }}
              />
            </span>
            {lane.actor && <span style={{ flex: "none" }}><ActorOpenLink actor={lane.actor} scope={scope} /></span>}
          </span>
        );
      },
    },
    {
      key: "area", label: "Area", help: WORKFLOW_HELP.laneArea, minWidth: "8rem", optional: true, tier: { slot: 2, line: "upper" },
      render: ({ lane }) => {
        if (lane.kind !== "lane") return dash;
        if (!editable) return orDash(lane.area_id ? areaName.get(lane.area_id) : null);
        return (
          <CreatableSelect
            inline helpNotNeeded label={`Area of lane ${lane.name}`} value={lane.area_id ?? ""} clearLabel="No area"
            options={areas.map((a) => ({ value: a.id, label: a.name }))}
            onChange={(value) => edit((c) => updateLane(c, lane.id, { area_id: value || null }))}
            onCreate={(name) => edit((c) => addAreaToLane(c, lane.id, name))}
          />
        );
      },
    },
    ...(editable ? [{
      key: "actions", label: "", fixedWidth: ACTIONS_WIDTH,
      render: ({ lane }: LaneRowData) => <RowButtons noun={`${lane.kind} ${lane.name}`} items={laneMenu(lane)} />,
    }] : []),
  ];

  const lanesShown = useOptionalColumns("workflow_pools_and_lanes", allLaneColumns, { empty: content.lanes.length === 0, size: "sm" });

  const areaMenu = (area: Area): ActionMenuItem[] => [
    { label: "Delete area", danger: true, onSelect: () => edit((c) => removeArea(c, area.id)) },
  ];
  const areaColumns: DirectoryColumn<Area>[] = [
    ...(hasGrips(orderedAreas, flatRules) ? [gripColumn<Area>((area) => area.id)] : []),
    {
      key: "name", label: "Area", width: "34%", help: WORKFLOW_HELP.areaName,
      render: (area) => <RowName label="Area name" value={area.name} editable={editable} selectOnMount={fresh === area.id} onCommit={(name) => edit((c) => updateArea(c, area.id, { name }))} />,
    },
    {
      key: "line", label: "Line above", help: WORKFLOW_HELP.areaLine, fixedWidth: "8rem", tier: { slot: 1, line: "upper" },
      render: (area) => (editable ? (
        <InlineCheckbox ariaLabel={`Line above area ${area.name}`} checked={area.line_above} onChange={(line_above) => edit((c) => updateArea(c, area.id, { line_above }))} />
      ) : <span className={area.line_above ? undefined : "text-muted"}>{area.line_above ? "Yes" : "No"}</span>),
    },
    {
      key: "line_label", label: "Line label", help: WORKFLOW_HELP.areaLineName, minWidth: "12rem", tier: { slot: 2, line: "upper" },
      render: (area) => (editable ? (
        <InlineTextInput
          ariaLabel={`Line label of area ${area.name}`} value={area.line_label} disabled={!area.line_above} commitOnBlur
          onChange={(line_label) => edit((c) => updateArea(c, area.id, { line_label: line_label.trim() }))}
        />
      ) : orDash(area.line_above ? area.line_label : null)),
    },
    ...(editable ? [{
      key: "actions", label: "", fixedWidth: ACTIONS_WIDTH,
      render: (area: Area) => <RowButtons noun={`area ${area.name}`} items={areaMenu(area)} />,
    }] : []),
  ];

  const stageColumns: DirectoryColumn<Stage>[] = [
    ...(hasGrips(orderedStages, flatRules) ? [gripColumn<Stage>((stage) => stage.id)] : []),
    {
      key: "name", label: "Name",
      render: (stage) => <RowName label="Stage name" value={stage.name} editable={editable} selectOnMount={fresh === stage.id} onCommit={(name) => edit((c) => updateStage(c, stage.id, name))} />,
    },
    ...(editable ? [{
      key: "actions", label: "", fixedWidth: ACTIONS_WIDTH,
      render: (stage: Stage) => (
        <RowButtons
          noun={`stage ${stage.name}`}
          items={[{ label: "Delete stage", danger: true, onSelect: () => edit((c) => removeStage(c, stage.id)) }]}
        />
      ),
    }] : []),
  ];

  const add = (label: string, onClick: () => void, disabled = false) => (
    <button type="button" className="btn btn-sm" disabled={disabled} onClick={onClick}>{label}</button>
  );
  const bounded = (width: string, table: ReactNode) => <div style={{ maxWidth: width }}>{table}</div>;

  return (
    <>
      <HeadedSection
        title="Pools and lanes" context={context} help={WORKFLOW_HELP.laneKind}
        actions={(
          <span className="row" style={{ gap: "var(--space-2)", flexWrap: "nowrap" }}>
            {lanesShown.chooser}
            {editable && (
              <MenuButton
                label="Add" size="sm" menuLabel="Add to pools and lanes" help={WORKFLOW_HELP.laneAdd}
                items={[
                  { key: "pool", label: "Pool", disabled: content.lanes.length >= LIMITS.lanes, onSelect: newPool },
                  { key: "lane", label: "Lane", disabled: content.lanes.length >= LIMITS.lanes, onSelect: newLooseLane },
                ]}
              />
            )}
          </span>
        )}
      >
        {pools.length === 0 && looseLanes.length === 0 ? <p className="text-muted" style={{ margin: 0 }}>This workflow has no pools or lanes.</p> : (
          <RowReorder
            rows={laneRows} enabled={editable} noun="lane" labelOf={(id) => laneById.get(id)?.name ?? ""} {...laneRules}
            onMove={(move) => {
              const lane = laneById.get(move.id);
              if (lane) moveInList(move, moveLaneTo, `${lane.kind} ${lane.name}`, lane.kind === "pool" ? looseLanes.length : 0);
            }}
          >
            {bounded(POOLS_TABLE_WIDTH, (
              // filter-not-needed: the pools and lanes of one workflow
              <DirectoryTable
                ariaLabel="Pools and lanes" columns={lanesShown.columns} rows={treeRows} rowKey={(row) => row.lane.id} emptyState={null} compactLines
              />
            ))}
          </RowReorder>
        )}
      </HeadedSection>
      <HeadedSection
        title="Areas" context={context} help={WORKFLOW_HELP.areas}
        actions={editable ? (
          <span className="row" style={{ gap: "var(--space-2)" }}>
            {add("New area", () => {
              let id = "";
              edit((c) => { const made = addArea(c, { name: freeName(c.areas.map((a) => a.name), "Area"), line_above: false, line_label: "" }); id = made.id; return made.content; });
              setFresh(id);
            }, areas.length >= LIMITS.areas)}
            <ActionMenu
              size="sm" triggerLabel="Actions for areas"
              items={[{ label: "Add the standard areas", disabled: areas.length >= LIMITS.areas, onSelect: () => edit(addStandardAreas) }]}
            />
          </span>
        ) : undefined}
      >
        {areas.length === 0 ? (
          <div className="stack" style={{ gap: "var(--space-2)", alignItems: "flex-start" }}>
            <p className="text-muted" style={{ margin: 0 }}>
              This workflow has no areas. The standard areas are {STANDARD_AREAS.map(([name]) => name).join(", ")}.
            </p>
            {editable && <button type="button" className="btn btn-sm" onClick={() => edit(addStandardAreas)}>Add the standard areas</button>}
          </div>
        ) : (
          <RowReorder
            rows={orderedAreas} enabled={editable} {...flatRules} noun="area" labelOf={(id) => areas.find((a) => a.id === id)?.name ?? ""}
            onMove={(move) => moveInList(move, moveAreaTo, `area ${areas.find((a) => a.id === move.id)?.name ?? ""}`)}
          >
            {bounded(AREAS_TABLE_WIDTH, (
              // filter-not-needed: the areas of one service blueprint
              <DirectoryTable
                ariaLabel="Areas" columns={areaColumns} rows={areas} rowKey={(area) => area.id} emptyState={null} compactLines
              />
            ))}
          </RowReorder>
        )}
      </HeadedSection>
      <HeadedSection
        title="Stages" context={context} help={WORKFLOW_HELP.stages}
        actions={editable ? add("New stage", () => {
          let id = "";
          edit((c) => { const made = addStage(c, freeName(c.stages.map((s) => s.name), "Stage")); id = made.id; return made.content; });
          setFresh(id);
        }, stages.length >= LIMITS.stages) : undefined}
      >
        {stages.length === 0 ? <p className="text-muted" style={{ margin: 0 }}>This workflow has no stages.</p> : (
          <RowReorder
            rows={orderedStages} enabled={editable} {...flatRules} noun="stage" labelOf={(id) => stages.find((x) => x.id === id)?.name ?? ""}
            onMove={(move) => moveInList(move, moveStageTo, `stage ${stages.find((x) => x.id === move.id)?.name ?? ""}`)}
          >
            {bounded(STAGES_TABLE_WIDTH, (
              // filter-not-needed: the stages of one workflow
              <DirectoryTable ariaLabel="Stages" columns={stageColumns} rows={stages} rowKey={(stage) => stage.id} emptyState={null} />
            ))}
          </RowReorder>
        )}
      </HeadedSection>
    </>
  );
}
