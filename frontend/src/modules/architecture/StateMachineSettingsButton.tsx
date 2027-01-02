/**
 * Module: modules/architecture/StateMachineSettingsButton
 *
 * The gear beside Export in the state machine editor's toolbar: a `SettingsPopoverButton` holding the diagram-level Line hops
 * and default Line shape (stored with the diagram, applying to every viewer and export) and the viewer's own display
 * settings, Snap to grid (this browser) and Always show attach points (the person's account), which are never exported.
 */
import { AttachPointsSetting } from "../../components/AttachPointsSetting";
import { LineHopsSetting } from "../../components/LineHopsSetting";
import { LineShapeSelect } from "../../components/LineShapeSelect";
import type { LineShape } from "../../components/graphLinePath";
import { SettingsPopoverButton } from "../../components/SettingsPopoverButton";
import { SnapToGridSetting } from "../../components/SnapToGridSetting";

/**
 * @param lineHops Whether the diagram draws a small arc where a transition crosses another.
 * @param disabled True when Line hops cannot be changed (a read-only diagram, or a save in progress).
 * @param mayEdit False hides the settings stored with the diagram, for a reader who may not change it; their own stay.
 * @param unavailableReason Why Line hops cannot be changed (a read-only diagram), or `null`.
 * @param onLineHopsChange Called with the new Line hops setting.
 * @param lineShape How a transition or leader with no shape of its own is drawn.
 * @param onLineShapeChange Called with the new default shape.
 * @param snapToGrid Whether Snap to grid is on.
 * @param onSnapToGridChange Called with the new setting.
 * @param attachPointsAlways Whether attach points are always drawn (off: only near the pointer).
 * @param onAttachPointsAlwaysChange Called with the new setting.
 */
export function StateMachineSettingsButton({
  lineHops, mayEdit = true, disabled, unavailableReason, onLineHopsChange, lineShape, onLineShapeChange, snapToGrid, onSnapToGridChange, attachPointsAlways, onAttachPointsAlwaysChange,
}: {
  lineHops: boolean;
  mayEdit?: boolean;
  disabled: boolean;
  unavailableReason?: string | null;
  onLineHopsChange: (next: boolean) => void;
  lineShape: LineShape;
  onLineShapeChange: (next: LineShape) => void;
  snapToGrid: boolean;
  onSnapToGridChange: (next: boolean) => void;
  attachPointsAlways: boolean;
  onAttachPointsAlwaysChange: (next: boolean) => void;
}) {
  return (
    <SettingsPopoverButton
      label={`Diagram settings: line hops ${lineHops ? "on" : "off"}, snap to grid ${snapToGrid ? "on" : "off"}, attach points ${attachPointsAlways ? "always shown" : "near the pointer"}${lineShape === "straight" ? "" : `, line shape ${lineShape}`}`}
      title="Diagram settings" marked={lineHops || lineShape !== "straight" || snapToGrid || attachPointsAlways}
    >
      <div className="stack" style={{ gap: "var(--space-2)" }}>
        {mayEdit && <LineHopsSetting checked={lineHops} disabled={disabled} unavailableReason={unavailableReason} onChange={onLineHopsChange} />}
        {mayEdit && <LineShapeSelect value={lineShape} disabled={disabled} onChange={(next) => { if (next) onLineShapeChange(next); }} />}
        <SnapToGridSetting checked={snapToGrid} onChange={onSnapToGridChange} />
        <AttachPointsSetting checked={attachPointsAlways} onChange={onAttachPointsAlwaysChange} />
      </div>
    </SettingsPopoverButton>
  );
}
