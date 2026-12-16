/**
 * Module: components/graphPinCluster
 *
 * The grouping rule of crowded graph canvas pins: a pure function, no React, so the canvas and its tests share one rule.
 *
 * Responsibilities: split pins into those drawn on their own and groups drawn as one marker, from the pins' places in
 * canvas units and the zoom.
 *
 * Design decisions:
 * - The grid is in canvas units (a cell is `GRAPH_PIN_CLUSTER_CELL_PX / zoom` wide, anchored at the canvas origin), so
 *   panning never regroups pins; only a change of zoom does. A grid fixed to the screen would regroup pins as they cross
 *   its lines.
 * - A cell holding one pin leaves it alone; a cell holding several makes one group at the members' mean place.
 *   Pins at the same place stay grouped at every zoom (they overlap at every zoom), so a group is always opened
 *   from its list.
 * - Only pins that opt in (`cluster`) are grouped; the rest keep their own marker.
 */
import type { GraphCanvasPin } from "./GraphCanvas";
import { pinScale } from "./graphPinScale";

/** The width, in screen pixels, of one grouping cell: a little more than a marker, so touching markers share a cell. */
export const GRAPH_PIN_CLUSTER_CELL_PX = 32;

/** A pin with the place it is drawn at, in canvas units. */
export interface PlacedPin {
  pin: GraphCanvasPin;
  x: number;
  y: number;
}

/** A group of pins drawn as one marker. */
export interface PinCluster {
  /** Names the cell, so the group keeps its identity while its members change. */
  key: string;
  /** The members, in the order they were given. */
  pins: GraphCanvasPin[];
  /** The mean place of the members, in canvas units. */
  x: number;
  y: number;
}

/**
 * @param places The pins and where each is drawn, in canvas units (extra fields travel with a place).
 * @param zoom The diagram's zoom, 1 for its own size.
 * @returns `singles`, the places drawn on their own (in the order given), and `clusters`, the groups of two or more.
 */
export function clusterPins<T extends PlacedPin>(places: T[], zoom: number): { singles: T[]; clusters: PinCluster[] } {
  const cell = GRAPH_PIN_CLUSTER_CELL_PX / Math.max(zoom, 0.01);
  const cells = new Map<string, T[]>();
  const order: Array<string | T> = [];
  for (const place of places) {
    // A pin not offered at this zoom is not drawn, so it neither groups nor is grouped.
    if (!place.pin.cluster || pinScale(zoom, place.pin.scaling) === null) {
      order.push(place);
      continue;
    }
    const key = `${Math.floor(place.x / cell)}:${Math.floor(place.y / cell)}`;
    const members = cells.get(key);
    if (members) members.push(place);
    else {
      cells.set(key, [place]);
      order.push(key);
    }
  }
  const singles: T[] = [];
  const clusters: PinCluster[] = [];
  for (const entry of order) {
    if (typeof entry !== "string") {
      singles.push(entry);
      continue;
    }
    const members = cells.get(entry) ?? [];
    if (members.length === 1) {
      singles.push(members[0]);
      continue;
    }
    clusters.push({
      key: entry,
      pins: members.map((m) => m.pin),
      x: members.reduce((sum, m) => sum + m.x, 0) / members.length,
      y: members.reduce((sum, m) => sum + m.y, 0) / members.length,
    });
  }
  return { singles, clusters };
}
