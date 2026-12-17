/**
 * Module: modules/workflow_capture/laneLabels
 *
 * The words written on a pool or lane of a drawing, from the workflow's "Lane labels" setting, the lane's name and its
 * actor. The server writes downloads by the same rule (`lane_labels.py`); `laneLabelCases.json` holds both to it.
 *
 * Design decisions: a lane with no actor, or whose actor the viewer cannot open, always shows its name.
 */
import type { Lane, LaneLabel } from "./types";

/** @returns The words for a lane named `name` whose actor is `actor`, under `mode`. */
export function laneLabel(mode: LaneLabel, name: string, actor: string | null): string {
  if (actor === null || mode === "name") return name;
  return mode === "actor" ? actor : `${name} (${actor})`;
}

/** The words a screen writes on `lane`. */
export function shownLaneLabel(mode: LaneLabel, lane: Pick<Lane, "name" | "actor">): string {
  return laneLabel(mode, lane.name, lane.actor && !lane.actor.locked ? lane.actor.name : null);
}

/** The words a screen writes on each pool and lane of `lanes`, by id. */
export function laneWordsOf(mode: LaneLabel, lanes: readonly Pick<Lane, "id" | "name" | "actor">[]): Map<string, string> {
  return new Map(lanes.map((lane) => [lane.id, shownLaneLabel(mode, lane)]));
}
