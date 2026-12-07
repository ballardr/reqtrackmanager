/**
 * Module: components/useMeasuredSizes
 *
 * Remembers the size React Flow measured for each box of a canvas and gives it back with the box.
 *
 * Design decisions: React Flow treats a box handed to it without `measured` as unmeasured and observes it again, from
 * inside its own resize callback when a measurement causes the redraw, which the browser reports as a resize loop. A
 * remembered size is given back only while it is the size the box is drawn at, so a box that changes size is measured
 * (and its attach points placed) afresh.
 *
 * External dependencies: React; the `dimensions` node changes of `@xyflow/react`.
 */
import { useCallback, useState } from "react";

/** A box's size in canvas units. */
interface Size {
  width: number;
  height: number;
}

/** The part of a React Flow node change this hook reads. */
interface MeasuringChange {
  type: string;
  id?: string;
  dimensions?: Partial<Size>;
}

/**
 * The measured sizes of a canvas's boxes.
 *
 * @returns `record`, called with every batch of node changes; and `measuredAt`, giving the `measured` property to spread
 *   onto a box drawn at a size (empty when that size has not been measured).
 */
export function useMeasuredSizes() {
  const [sizes, setSizes] = useState<ReadonlyMap<string, Size>>(() => new Map());
  const record = useCallback((changes: readonly MeasuringChange[]) => {
    const found = changes.flatMap((c) => (
      c.type === "dimensions" && c.id !== undefined && c.dimensions?.width && c.dimensions.height
        ? [[c.id, { width: c.dimensions.width, height: c.dimensions.height }] as const]
        : []
    ));
    if (found.length === 0) return;
    setSizes((current) => {
      const changed = found.filter(([id, size]) => current.get(id)?.width !== size.width || current.get(id)?.height !== size.height);
      return changed.length === 0 ? current : new Map([...current, ...changed]);
    });
  }, []);
  const measuredAt = useCallback((id: string, width: number, height: number): { measured?: Size } => {
    const size = sizes.get(id);
    return size && size.width === width && size.height === height ? { measured: size } : {};
  }, [sizes]);
  return { record, measuredAt };
}
