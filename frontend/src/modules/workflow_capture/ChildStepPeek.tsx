/**
 * Module: modules/workflow_capture/ChildStepPeek
 *
 * The control on a step that has child steps, which shows them without leaving the view: a small count button whose hover
 * card, and whose pop-over once it is pressed, draw the flow of the child steps and list them. One component serves the
 * BPMN view and the Service blueprint.
 *
 * Responsibilities:
 * - Draw the trigger (a chevron and the number of child steps) named for its step.
 * - Open a read-only preview (`ChildFlowDiagram`) on hover and on keyboard focus, as the outline's connections card does.
 * - Open, on a press (mouse, touch, Enter or Space), a pop-over with the same drawing and the child steps as rows, each opening
 *   that step's editor, and, where the view can drill in, a row that opens the parent's sub-process and one for each child
 *   step that has child steps of its own (a child shows its own count, and its children are one level further in).
 *
 * Design decisions:
 * - Two surfaces because a hover card holds no tab stop: the preview is for looking, the pop-over, which holds focus and
 *   returns it to the trigger on Escape, is for acting. The preview is withheld while the pop-over is open and until the
 *   pointer or focus has left the trigger afterwards, so the two never show together.
 * - Screen only; the drawings and downloads keep the "N child steps" words.
 * - The rows are an `ActionMenuList`, so a row reads and moves as every other list a control opens.
 * - The trigger is positioned by its host (a pin of the BPMN canvas, a corner of a blueprint card), never by this component.
 *   The host also sizes it, through `--graph-pin-scale` (`childPeekScale`), and omits it when the diagram is zoomed out too far.
 *
 * External dependencies: `HoverCard`, `Popover`, `ActionMenuList`, `ChildFlowDiagram`, `contentModel`.
 */
import { ChevronDown } from "lucide-react";
import { useRef, useState, type CSSProperties } from "react";

import { ActionMenuList, type ActionMenuItem } from "../../components/ActionMenu";
import { CellText } from "../../components/CellText";
import { HoverCard } from "../../components/HoverCard";
import { Popover } from "../../components/Popover";
import { ChildFlowDiagram } from "./ChildFlowDiagram";
import { isNew, siblingsOf } from "./contentModel";
import { stepKindLabel, type Step, type WorkflowContent } from "./types";
import "./childPeek.css";

/** The width, in pixels, a drawing may take in the preview card and in the pop-over before it scrolls. */
const PREVIEW_ROOM = 340;
const POPOVER_ROOM = 440;

/** A step's number and name, as the headings and the trigger's name say it. */
const titleOf = (step: Pick<Step, "number" | "name">): string => [step.number, step.name].filter(Boolean).join(" ");

/**
 * @param content The content the step is in; the child steps are read from it.
 * @param step The parent step.
 * @param codeOf A step's code as the viewer sees it.
 * @param onOpenStep Opens the editor of a child step.
 * @param onOpenSubProcess Opens the parent as a level of its own; omit where the view cannot.
 * @param className Extra class of the trigger's wrapper (the host's placement).
 * @param style Extra style of the trigger's wrapper.
 * @returns The trigger, or nothing when the step has no children.
 */
export function ChildStepPeek({
  content, step, codeOf, onOpenStep, onOpenSubProcess, className, style,
}: {
  content: WorkflowContent; step: Pick<Step, "id" | "number" | "name">; codeOf: (uniqueCode: string) => string;
  onOpenStep: (stepId: string) => void; onOpenSubProcess?: (stepId: string) => void; className?: string; style?: CSSProperties;
}) {
  const [open, setOpen] = useState(false);
  const [settling, setSettling] = useState(false);
  const trigger = useRef<HTMLButtonElement>(null);
  const children = siblingsOf(content, step.id);
  if (children.length === 0) return null;

  const count = children.length;
  const words = `${count} child ${count === 1 ? "step" : "steps"}`;
  const heading = `Child steps of ${titleOf(step)}`;
  const label = `${heading}: ${children.map((child) => child.name).join(", ")}`;
  const settle = () => { if (!open) setSettling(false); };

  const grandchildren = (child: Step) => siblingsOf(content, child.id).length;
  const items: ActionMenuItem[] = [
    ...(onOpenSubProcess ? [{ key: "sub-process", label: "Open sub-process", emphasised: true, onSelect: () => onOpenSubProcess(step.id) }] : []),
    ...children.map((child) => ({
      key: child.id,
      label: <CellText lines={2} plain={titleOf(child)}>{titleOf(child)}</CellText>,
      hint: [
        isNew(child.id) ? "" : codeOf(child.unique_code), stepKindLabel(child),
        grandchildren(child) > 0 ? `${grandchildren(child)} child ${grandchildren(child) === 1 ? "step" : "steps"}` : "",
      ].filter(Boolean).join(" · "),
      onSelect: () => onOpenStep(child.id),
    })),
    // A child step with child steps of its own opens as the next level, where its own peek lists them.
    ...(onOpenSubProcess ? children.filter((child) => grandchildren(child) > 0).map((child) => ({
      key: `sub-process-${child.id}`,
      label: <CellText lines={2} plain={`Open sub-process of ${titleOf(child)}`}>{`Open sub-process of ${titleOf(child)}`}</CellText>,
      onSelect: () => onOpenSubProcess(child.id),
    })) : []),
  ];

  return (
    <>
      <HoverCard
        focusable={false} focusWithin suspended={open || settling} className={["child-peek", className].filter(Boolean).join(" ")} style={style}
        card={() => (
          <div className="child-peek__body">
            <p className="child-peek__heading">{heading}</p>
            <ChildFlowDiagram content={content} parentId={step.id} room={PREVIEW_ROOM} label={label} scrollable={false} />
          </div>
        )}
      >
        <button
          ref={trigger} type="button" className="child-peek__trigger" aria-haspopup="dialog" aria-expanded={open}
          aria-label={`Show ${words} of ${titleOf(step)}`}
          onClick={() => { setSettling(true); setOpen(true); }}
          onBlur={settle} onMouseLeave={settle} onMouseEnter={settle}
        >
          <ChevronDown aria-hidden="true" />
          {count}
        </button>
      </HoverCard>
      {open && (
        <Popover anchorRef={trigger} onClose={() => setOpen(false)} title={heading} fit align="start">
          <div className="child-peek__body">
            <p className="child-peek__heading">{heading}</p>
            <ChildFlowDiagram content={content} parentId={step.id} room={POPOVER_ROOM} label={label} />
            <ActionMenuList label={`${words} of ${titleOf(step)}`} items={items} onSelect={() => setOpen(false)} />
          </div>
        </Popover>
      )}
    </>
  );
}
