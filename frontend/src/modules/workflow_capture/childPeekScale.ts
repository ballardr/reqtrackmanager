/**
 * Module: modules/workflow_capture/childPeekScale
 *
 * The size rule of the child step marker on the BPMN view and the Service blueprint: one place for the zoom limits so the
 * two views agree.
 *
 * Design decisions: the marker is drawn at full size from zoom 1, shrinks to 60 per cent of it as the diagram zooms out and
 * is not offered below 40 per cent zoom, where a step is about as small as its marker; the step's other ways in (opening
 * it, the outline, the element editor) do not depend on the marker. The blueprint grid scales its contents with the
 * zoom, so it counters that scale to land on the same marker size as the BPMN canvas.
 */
import { pinScale, type GraphPinScaling } from "../../components/graphPinScale";

/** The zoom below which no marker is offered, and the share of full size the marker has there. */
export const CHILD_PEEK_SCALING: GraphPinScaling = { hideBelowZoom: 0.4, minScale: 0.6 };

/**
 * @param zoom The service blueprint grid's zoom, 1 for the size a download is drawn at.
 * @returns The scale to give the marker inside the grid, so it reads at the BPMN canvas's size, or null when no marker is
 *   offered at this zoom.
 */
export function blueprintMarkerScale(zoom: number): number | null {
  const scale = pinScale(zoom, CHILD_PEEK_SCALING);
  return scale === null ? null : scale / zoom;
}
