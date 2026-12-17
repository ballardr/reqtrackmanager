/**
 * Module: modules/workflow_capture/StepTypeGlyph
 *
 * One step type's BPMN symbol as a small picture, drawn from the same shapes the BPMN view uses, so what a person picks looks
 * like what the diagram shows.
 *
 * Design decisions:
 * - An event is shown as an intermediate event (a ring), because its look is derived from its connections and the chooser
 *   chooses the type.
 * - The picture is decorative: the name beside it is the accessible name.
 */
import { BPMN_SIZES } from "./bpmnNotation";
import { shapeSvg } from "./bpmnShapes";
import type { DrawnType } from "./outline";
import type { EventTrigger, StepType } from "./types";

/** The box every glyph fits, in pixels. */
const GLYPH_WIDTH = 36;
const GLYPH_HEIGHT = 26;

/**
 * @param type The step type.
 * @param trigger The marker an event carries.
 */
export function StepTypeGlyph({ type, trigger = "none" }: { type: StepType; trigger?: EventTrigger }) {
  const drawn: DrawnType = type === "event" ? "intermediate_event" : type;
  const size = BPMN_SIZES[drawn];
  return (
    <img
      src={`data:image/svg+xml;utf8,${encodeURIComponent(shapeSvg(drawn, size.width, size.height, trigger))}`}
      alt="" width={GLYPH_WIDTH} height={GLYPH_HEIGHT} style={{ objectFit: "contain" }}
    />
  );
}
