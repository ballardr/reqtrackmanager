/**
 * Module: modules/workflow_capture/useBlueprintZoom
 *
 * Joins the service blueprint grid's zoom to the zoom controls a page draws elsewhere (its toolbar).
 *
 * Responsibilities: hold the zoom the grid reports, give the grid the `controls` handle and `onZoomChange` callback, and
 * return the shared `ZoomControls` row wired to that handle.
 *
 * Design decisions: the grid owns the zoom (it knows its box and the point to keep under the pointer), so the row calls the
 * grid's handle and shows the zoom the grid reports; nothing here computes a zoom.
 *
 * External dependencies: `ZoomControls`, `blueprintZoom` (the limits), `BlueprintGrid` (the handle's type).
 */
import { useRef, useState, type ReactElement, type RefObject } from "react";

import { ZoomControls } from "../../components/ZoomControls";
import type { BlueprintZoomControls } from "./BlueprintGrid";
import { ZOOM_MAX, ZOOM_MIN } from "./blueprintZoom";

/**
 * @returns `controls` and `onZoomChange` for the `BlueprintGrid`, and `row`, the zoom controls to place on the page.
 */
export function useBlueprintZoom(): {
  controls: RefObject<BlueprintZoomControls | null>;
  onZoomChange: (zoom: number) => void;
  row: ReactElement;
} {
  const controls = useRef<BlueprintZoomControls | null>(null);
  const [zoom, setZoom] = useState(1);
  const row = (
    <ZoomControls
      zoom={zoom} canZoomIn={zoom < ZOOM_MAX} canZoomOut={zoom > ZOOM_MIN} label="Zoom the service blueprint"
      onZoomIn={() => controls.current?.zoomIn()} onZoomOut={() => controls.current?.zoomOut()}
      onReset={() => controls.current?.reset()} onFit={() => controls.current?.fit()}
    />
  );
  return { controls, onZoomChange: setZoom, row };
}
