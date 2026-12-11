/**
 * Module: modules/workflow_capture/WorkflowStructure
 *
 * The lists a workflow keeps that its steps are placed by: pools and the lanes in them, the areas of a service blueprint
 * and its stages. Each list is edited in place; a name typed on a step that is not in a list is added to it, and a
 * name changed here changes it on every step.
 *
 * Responsibilities:
 * - Add, rename, reorder and delete pools, lanes, areas and stages in the edited content (`contentModel`); each list is
 *   reordered through the shared `RowReorder` (a grip on each row), within its own group: pools among pools, the lanes of a
 *   pool among themselves, lanes of no pool among themselves, areas and stages each in their list.
 * - Set a lane's area and actor, an area's line and its name, and a lane's pool, in a panel that opens under the row.
 * - Offer the five standard areas, from the Areas group's actions menu.
 * - Draw pools and lanes as a tree through the shared `TreeRow`: a lane under its pool, a pool that folds, a lane that
 *   belongs to no pool at the root.
 *
 * Design decisions:
 * - Each group has one Add control in its heading (a menu of Pool and Lane for the first); an addition is made at once with
 *   a free name that is selected for typing, because these lists are built by adding several in a row.
 * - A row is as wide as its controls and its actions menu follows them (`ItemRow` `actionsFollowContent`): the name column
 *   is one width in every row of a list (a child's name field is narrower by its indent, so the columns after it start at
 *   the same place at every depth), and when any lane has an actor a column of `ACTOR_WIDTH` follows it in every row, so the
 *   menus stay in one column directly after the controls. A list is also bounded in width (`TREE_LIST_WIDTH`,
 *   `NAME_LIST_WIDTH`) so a panel under a row does not stretch across the card.
 * - Every change is an undo step of the editor and is stored by its save, like a change made to a step.
 * - Deleting a pool deletes its lanes; steps set in a deleted pool, lane or stage continue from the step above.
 * - A read-only viewer sees the lists as text.
 *
 * External dependencies: `contentModel`, `TreeRow`, `RowReorder`, `CreatableSelect`, `ActorParts`.
 */
import { useState, type ReactNode } from "react";

import { ActionMenu, type ActionMenuItem } from "../../components/ActionMenu";
import { CellText } from "../../components/CellText";
import { CheckboxField, InlineTextInput } from "../../components/FormFields";
import { FormGrid } from "../../components/FormGrid";
import { HeadedSection } from "../../components/HeadedSection";
import { ItemRow } from "../../components/ItemRow";
import { MenuButton } from "../../components/MenuButton";
import { ReorderGrip, RowReorder, type ReorderRow, type RowMove } from "../../components/RowReorder";
import { TreeRow, TreeRowDetails } from "../../components/TreeRow";
import { treeGuides, type TreeGuide } from "../../components/treeGuides";
import { useToast } from "../../context/ToastContext";
import { ActorLink } from "./ActorParts";
import type { WorkflowApi, WorkflowScope } from "./api";
import { CommitField } from "./CommitFields";
import { LaneDetailsFields } from "./LaneStageEditors";
import {
  addArea, addLane, addStage, addStandardAreas, freeName, laneNameProblem, LIMITS, moveAreaTo, moveLaneTo, moveStageTo, removeArea,
  removeLane, removeStage, updateArea, updateLane, updateStage,
} from "./contentModel";
import { WORKFLOW_HELP } from "./help";
import type { Area, Lane, Stage, WorkflowContent } from "./types";
import type { WorkflowEditor } from "./useWorkflowEditor";

const byPosition = <T extends { position: number }>(items: readonly T[]): T[] => [...items].sort((a, b) => a.position - b.position);

/** The widest a list of rows is drawn: the list of pools and lanes also holds each lane's actor, and the lists of areas and
 * stages hold only a name. */
const TREE_LIST_WIDTH = "44rem";
const NAME_LIST_WIDTH = "26rem";
/** The gap after a row's grip, and the room a grip and its gap take: a panel under a row is indented by it to stay level
 * with the row's name. */
const GRIP_GAP = "var(--space-1)";
const GRIP_OFFSET = "calc(var(--control-height-sm, 28px) + var(--space-1))";
/** The width of the name column (a name field, with the room a tree row's indent takes from it) and of the actor column. */
const NAME_WIDTH = "18rem";
const ACTOR_WIDTH = "14rem";

/**
 * The name column of a row: the text, or its name field where the viewer may change it.
 *
 * @param label The field's accessible name.
 * @param value The name.
 * @param editable Whether the viewer may change it.
 * @param onCommit Called with the trimmed new name.
 * @param selectOnMount Focus the field when it appears (a row just added).
 * @returns The column, `NAME_WIDTH` wide less the indent of a tree row (`--tree-depth`), so the column after it starts at
 *   the same place at every depth.
 */
function RowName({
  label, value, editable, onCommit, selectOnMount,
}: { label: string; value: string; editable: boolean; onCommit: (value: string) => void; selectOnMount?: boolean }) {
  return (
    <span style={{ display: "block", flex: "0 1 auto", minWidth: 0, width: `calc(${NAME_WIDTH} - var(--tree-depth, 0) * var(--tree-indent))` }}>
      {editable ? (
        <InlineTextInput
          ariaLabel={label} value={value} commitOnBlur selectOnMount={selectOnMount}
          onChange={(next) => { if (next.trim()) onCommit(next.trim()); }}
        />
      ) : <CellText lines={2}>{value}</CellText>}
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
  const [open, setOpen] = useState<string | null>(null);
  const [fresh, setFresh] = useState<string | null>(null);
  const [folded, setFolded] = useState<ReadonlySet<string>>(new Set());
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
    { label: open === lane.id ? "Close details" : "Edit details", onSelect: () => setOpen(open === lane.id ? null : lane.id) },
    ...(lane.kind === "pool" ? [{ label: "Add lane", onSelect: () => newLane(lane) }] : []),
    {
      label: lane.kind === "pool" ? "Delete pool" : "Delete lane", danger: true,
      onSelect: () => edit((c) => removeLane(c, lane.id)),
    },
  ];
  const laneDetails = (lane: Lane) => (
    <LaneDetailsFields lane={lane} content={content} editor={editor} client={client} scope={scope} workflowId={workflowId} />
  );
  /** The pools and lanes in the order drawn: the lanes of no pool, then each pool with its lanes unless it is folded. */
  const treeRows = [
    ...looseLanes.map((lane) => ({ lane, depth: 0 })),
    ...pools.flatMap((pool) => [{ lane: pool, depth: 0 }, ...(folded.has(pool.id) ? [] : lanesOf(pool).map((lane) => ({ lane, depth: 1 })))]),
  ];
  const guides = treeGuides(treeRows.map((row) => row.depth));
  const branches = pools.some((pool) => lanesOf(pool).length > 0);
  const hasActors = content.lanes.some((lane) => lane.actor);
  const toggleFold = (id: string) => setFolded((prev) => { const next = new Set(prev); if (next.has(id)) next.delete(id); else next.add(id); return next; });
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
  const laneRow = (lane: Lane, depth: number, rowGuides: readonly TreeGuide[]) => {
    const children = lane.kind === "pool" ? lanesOf(lane).length : 0;
    const expanded = !folded.has(lane.id);
    return (
      <li key={lane.id} data-reorder-row>
        <div className="tree-host">
          <ItemRow
            as="div" data-stress-row actionsFollowContent
            actions={editable ? <ActionMenu size="sm" triggerLabel={`Actions for ${lane.kind} ${lane.name}`} items={laneMenu(lane)} /> : undefined}
          >
            <span className="row" style={{ gap: GRIP_GAP, flexWrap: "nowrap", alignItems: "center" }}>
              {editable && <ReorderGrip id={lane.id} />}
              <span style={{ flex: "0 1 auto", minWidth: 0 }}>
                <TreeRow
                  align="field" depth={depth} guides={rowGuides} hasChildren={children > 0} expanded={expanded} name={lane.name}
                  toggleLabel={`${expanded ? "Hide" : "Show"} the ${children} ${children === 1 ? "lane" : "lanes"} of pool ${lane.name}`}
                  reserveToggle={branches} onToggle={() => toggleFold(lane.id)}
                >
                  <RowName label={`${lane.kind === "pool" ? "Pool" : "Lane"} name`} value={lane.name} editable={editable} selectOnMount={fresh === lane.id} onCommit={(name) => rename(lane, name)} />
                </TreeRow>
              </span>
              {hasActors && (
                <span style={{ flex: "0 1 auto", minWidth: 0, width: ACTOR_WIDTH, marginInlineStart: "var(--space-1)" }}>
                  {lane.actor && <ActorLink actor={lane.actor} scope={scope} />}
                </span>
              )}
            </span>
          </ItemRow>
        </div>
        {editable && open === lane.id && (
          <div className="tree-host" style={{ paddingInlineStart: GRIP_OFFSET }}>
            <TreeRowDetails depth={depth} guides={rowGuides} childrenBelow={children > 0 && expanded} reserveToggle={branches}>
              {laneDetails(lane)}
            </TreeRowDetails>
          </div>
        )}
      </li>
    );
  };

  const areaMenu = (area: Area): ActionMenuItem[] => [
    { label: open === area.id ? "Close details" : "Edit details", onSelect: () => setOpen(open === area.id ? null : area.id) },
    { label: "Delete area", danger: true, onSelect: () => edit((c) => removeArea(c, area.id)) },
  ];
  const stageMenu = (stage: Stage): ActionMenuItem[] => [
    { label: "Delete stage", danger: true, onSelect: () => edit((c) => removeStage(c, stage.id)) },
  ];
  const add = (label: string, onClick: () => void, disabled = false) => (
    <button type="button" className="btn btn-sm" disabled={disabled} onClick={onClick}>{label}</button>
  );
  const list = (label: string, children: ReactNode, tree = false) => (
    <ul
      className={tree ? undefined : "stack"}
      style={{
        gap: tree ? undefined : "var(--space-1)", margin: 0, padding: 0, listStyle: "none", maxWidth: tree ? TREE_LIST_WIDTH : NAME_LIST_WIDTH,
        ["--tree-pad-y" as string]: tree ? "var(--space-1)" : undefined,
      }}
      aria-label={label}
    >
      {children}
    </ul>
  );

  return (
    <>
      <HeadedSection
        title="Pools and lanes" context={context} help={WORKFLOW_HELP.laneKind}
        actions={editable ? (
          <MenuButton
            label="Add" size="sm" menuLabel="Add to pools and lanes" help={WORKFLOW_HELP.laneAdd}
            items={[
              { key: "pool", label: "Pool", disabled: content.lanes.length >= LIMITS.lanes, onSelect: newPool },
              { key: "lane", label: "Lane", disabled: content.lanes.length >= LIMITS.lanes, onSelect: newLooseLane },
            ]}
          />
        ) : undefined}
      >
        {pools.length === 0 && looseLanes.length === 0 ? <p className="text-muted" style={{ margin: 0 }}>This workflow has no pools or lanes.</p> : (
          <RowReorder
            rows={laneRows} enabled={editable} noun="lane" labelOf={(id) => laneById.get(id)?.name ?? ""} allowSlot={laneLands}
            onMove={(move) => {
              const lane = laneById.get(move.id);
              if (lane) moveInList(move, moveLaneTo, `${lane.kind} ${lane.name}`, lane.kind === "pool" ? looseLanes.length : 0);
            }}
          >
            {list("Pools and lanes", treeRows.map((row, i) => laneRow(row.lane, row.depth, guides[i])), true)}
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
              items={[{ label: "Use the standard areas", disabled: areas.length >= LIMITS.areas, onSelect: () => edit(addStandardAreas) }]}
            />
          </span>
        ) : undefined}
      >
        {areas.length === 0 ? <p className="text-muted" style={{ margin: 0 }}>This workflow has no areas.</p> : (
          <RowReorder
            rows={orderedRows(areas)} enabled={editable} nest={false} noun="area" labelOf={(id) => areas.find((a) => a.id === id)?.name ?? ""}
            onMove={(move) => moveInList(move, moveAreaTo, `area ${areas.find((a) => a.id === move.id)?.name ?? ""}`)}
          >
            {list("Areas", areas.map((area) => (
          <li key={area.id} className="stack" style={{ gap: "var(--space-1)" }} data-reorder-row>
            <ItemRow
              as="div" data-stress-row actionsFollowContent
              actions={editable ? <ActionMenu size="sm" triggerLabel={`Actions for area ${area.name}`} items={areaMenu(area)} /> : undefined}
            >
              <span className="row" style={{ gap: GRIP_GAP, flexWrap: "nowrap", alignItems: "center" }}>
                {editable && <ReorderGrip id={area.id} />}
                <RowName label="Area name" value={area.name} editable={editable} selectOnMount={fresh === area.id} onCommit={(name) => edit((c) => updateArea(c, area.id, { name }))} />
              </span>
            </ItemRow>
            {area.line_above && (
              <span className="text-muted" style={{ paddingInlineStart: editable ? GRIP_OFFSET : undefined }}>{`Line above: ${area.line_label || "unnamed"}`}</span>
            )}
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
            rows={orderedRows(stages)} enabled={editable} nest={false} noun="stage" labelOf={(id) => stages.find((x) => x.id === id)?.name ?? ""}
            onMove={(move) => moveInList(move, moveStageTo, `stage ${stages.find((x) => x.id === move.id)?.name ?? ""}`)}
          >
            {list("Stages", stages.map((stage) => (
              <ItemRow
                as="li" key={stage.id} data-stress-row data-reorder-row actionsFollowContent
                actions={editable ? <ActionMenu size="sm" triggerLabel={`Actions for stage ${stage.name}`} items={stageMenu(stage)} /> : undefined}
              >
                <span className="row" style={{ gap: GRIP_GAP, flexWrap: "nowrap", alignItems: "center" }}>
                  {editable && <ReorderGrip id={stage.id} />}
                  <RowName label="Stage name" value={stage.name} editable={editable} selectOnMount={fresh === stage.id} onCommit={(name) => edit((c) => updateStage(c, stage.id, name))} />
                </span>
              </ItemRow>
            )))}
          </RowReorder>
        )}
      </HeadedSection>
    </>
  );
}
