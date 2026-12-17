/**
 * Module: modules/workflow_capture/contentIds
 *
 * Keeps the ids inside an edited content true: the ids the server gave to records made in the browser, and references to a
 * record that is absent from the content.
 *
 * Responsibilities:
 * - `renameIds`: carries a content to the server's ids for the records a save stored.
 * - `settleReferences`: repairs a reference to a record that is not in the content (a form that kept the id of a record
 *   made before a save, or of one an undo removed), so no browser-only id is ever stored or sent.
 *
 * Design decisions:
 * - Pure functions of values, like `contentModel`; both return the same object when there is nothing to change.
 * - A reference with no record behind it becomes empty (a place, a stage, a parent) or is dropped (a connection), the
 *   reading the server has for a deleted record.
 * - The drawing places are keyed by the ids they depend on, so their keys are renamed with the records.
 *
 * Dependencies: `contentModel` (`isNew`), `outline` (`resolveContent`).
 */
import { isNew } from "./contentModel";
import { resolveContent } from "./outline";
import type { WorkflowContent } from "./types";

/** `{an id made in the browser: the id the server gave it}`. */
export type IdMap = ReadonlyMap<string, string>;

const renamed = (map: IdMap, id: string): string => map.get(id) ?? id;
const renamedOrNull = (map: IdMap, id: string | null): string | null => (id === null ? null : renamed(map, id));

/**
 * The content with every record id and every reference renamed through `map`.
 *
 * @param content The content, whose records may carry browser ids.
 * @param map The server's id for each browser id a save stored.
 * @returns The content read again (`resolveContent`), or `content` itself when the map is empty.
 */
export function renameIds(content: WorkflowContent, map: IdMap): WorkflowContent {
  if (map.size === 0) return content;
  const places: WorkflowContent["drawing_places"] = {};
  for (const [key, place] of Object.entries(content.drawing_places)) {
    let next = key;
    for (const [made, stored] of map) next = next.split(made).join(stored);
    places[next] = place;
  }
  return resolveContent({
    ...content,
    drawing_places: places,
    lanes: content.lanes.map((l) => ({ ...l, id: renamed(map, l.id), pool_id: renamedOrNull(map, l.pool_id), area_id: renamedOrNull(map, l.area_id) })),
    areas: content.areas.map((a) => ({ ...a, id: renamed(map, a.id) })),
    stages: content.stages.map((s) => ({ ...s, id: renamed(map, s.id) })),
    steps: content.steps.map((s) => ({
      ...s, id: renamed(map, s.id), parent_step_id: renamedOrNull(map, s.parent_step_id),
      lane_id: renamedOrNull(map, s.lane_id), stage_id: renamedOrNull(map, s.stage_id),
    })),
    flows: content.flows.map((f) => ({
      ...f, id: renamed(map, f.id), source_step_id: renamed(map, f.source_step_id), target_step_id: renamed(map, f.target_step_id),
    })),
  });
}

/**
 * The content with each reference to a missing browser-made record repaired.
 *
 * @param content The content being edited.
 * @param settled The server's id for each browser id of an earlier save; a reference to one of those ids names the record
 *   the save stored, when the content holds it.
 * @returns A content with no reference to a browser id that has no record, or `content` itself when there is none.
 */
export function settleReferences(content: WorkflowContent, settled: IdMap): WorkflowContent {
  const known = new Set([
    ...content.lanes.map((l) => l.id), ...content.areas.map((a) => a.id), ...content.stages.map((s) => s.id),
    ...content.steps.map((s) => s.id),
  ]);
  let changed = false;
  const fix = (id: string | null): string | null => {
    if (id === null || !isNew(id) || known.has(id)) return id;
    changed = true;
    const stored = settled.get(id);
    return stored !== undefined && known.has(stored) ? stored : null;
  };
  const lanes = content.lanes.map((l) => {
    const pool_id = fix(l.pool_id);
    const area_id = fix(l.area_id);
    return pool_id === l.pool_id && area_id === l.area_id ? l : { ...l, pool_id, area_id };
  });
  const steps = content.steps.map((s) => {
    const parent_step_id = fix(s.parent_step_id);
    const lane_id = fix(s.lane_id);
    const stage_id = fix(s.stage_id);
    return parent_step_id === s.parent_step_id && lane_id === s.lane_id && stage_id === s.stage_id ? s : { ...s, parent_step_id, lane_id, stage_id };
  });
  const flows = content.flows.flatMap((f) => {
    const source = fix(f.source_step_id);
    const target = fix(f.target_step_id);
    if (source === null || target === null) return [];
    return source === f.source_step_id && target === f.target_step_id ? [f] : [{ ...f, source_step_id: source, target_step_id: target }];
  });
  return changed ? resolveContent({ ...content, lanes, steps, flows }) : content;
}
