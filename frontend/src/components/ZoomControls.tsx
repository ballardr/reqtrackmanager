/**
 * Module: components/ZoomControls
 *
 * A compact group of controls for a drawing that zooms: Zoom out, the current zoom (pressed to return to 100%), Zoom in and
 * Fit. Used by drawings made of plain markup (the service blueprint grid); the graph canvas draws React Flow's own controls.
 *
 * Responsibilities: name each control and show its shortcut in its tooltip. It draws a single row of small buttons and is
 * placed by the page, on its toolbar or above the drawing's box, so it never covers the drawing. It holds no zoom state: the
 * drawing owns it and handles the keys and gestures. It is a group, not a toolbar, so it can sit inside a page's toolbar.
 *
 * Dependencies: `IconAction`, `Tooltip`, `lucide-react`.
 */
import { Maximize, ZoomIn, ZoomOut } from "lucide-react";

import { IconAction } from "./IconAction";
import { Tooltip } from "./Tooltip";
import "./ZoomControls.css";

/**
 * @param zoom The drawing's zoom, 1 for its own size.
 * @param canZoomIn Whether the zoom is below its largest.
 * @param canZoomOut Whether the zoom is above its smallest.
 * @param label The group's accessible name.
 * @param onZoomIn Zooms in one step.
 * @param onZoomOut Zooms out one step.
 * @param onReset Returns to 100%.
 * @param onFit Zooms so the whole drawing is in view.
 */
export function ZoomControls({
  zoom, canZoomIn, canZoomOut, label, onZoomIn, onZoomOut, onReset, onFit,
}: {
  zoom: number;
  canZoomIn: boolean;
  canZoomOut: boolean;
  label: string;
  onZoomIn: () => void;
  onZoomOut: () => void;
  onReset: () => void;
  onFit: () => void;
}) {
  const percent = `${Math.round(zoom * 100)}%`;
  return (
    <div className="zoom-controls" role="group" aria-label={label}>
      <IconAction label="Zoom out" help="Shortcut: minus" disabled={!canZoomOut} onClick={onZoomOut}><ZoomOut /></IconAction>
      <Tooltip label={"Reset to 100%\nShortcut: 0"} wrap>
        <button type="button" className="btn btn-sm zoom-controls__value" aria-label={`Zoom ${percent}, reset to 100%`} onClick={onReset}>{percent}</button>
      </Tooltip>
      <IconAction label="Zoom in" help="Shortcut: plus" disabled={!canZoomIn} onClick={onZoomIn}><ZoomIn /></IconAction>
      <IconAction label="Fit to view" help="Zooms out until the whole grid is in view. Shortcut: F" onClick={onFit}><Maximize /></IconAction>
    </div>
  );
}
