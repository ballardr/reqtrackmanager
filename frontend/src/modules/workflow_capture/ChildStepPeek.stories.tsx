import type { Meta, StoryObj } from "@storybook/react-vite";
import { expect, fn, userEvent, waitFor, within } from "storybook/test";

import { buildUser, withRouter, withStatefulAuth } from "../../testing/storybook-helpers";
import { STRESS_TEXT } from "../../testing/stressFixtures";
import { ChildStepPeek } from "./ChildStepPeek";
import type { WorkflowContent } from "./types";
import { buildBpmnContent, buildContent, buildStep } from "./workflowFixtures";

const PARENT = { id: "step-3", number: "3", name: "Examine the patient" };

interface Args {
  content: WorkflowContent;
  step: typeof PARENT;
  onOpenStep: (stepId: string) => void;
  onOpenSubProcess?: (stepId: string) => void;
}

/** The control alone, with room around it for the card and the pop-over it opens. */
function Host({ content, step, onOpenStep, onOpenSubProcess }: Args) {
  return (
    <div style={{ padding: "4rem 2rem", minHeight: 420 }}>
      <ChildStepPeek content={content} step={step} codeOf={(code) => code} onOpenStep={onOpenStep} onOpenSubProcess={onOpenSubProcess} />
    </div>
  );
}

/** The control on a step with child steps: a preview on hover and focus, a pop-over with the drawing and the child steps on a press. */
const meta: Meta<typeof Host> = {
  title: "Modules/WorkflowCapture/ChildStepPeek",
  component: Host,
  decorators: [withStatefulAuth(buildUser()), withRouter("/")],
  args: { content: buildBpmnContent(), step: PARENT, onOpenStep: fn(), onOpenSubProcess: fn() },
  parameters: { a11y: { test: "error" }, layout: "fullscreen" },
};
export default meta;

type Story = StoryObj<typeof Host>;

const trigger = (canvasElement: HTMLElement) => within(canvasElement).getByRole("button", { name: /^Show 2 child steps of / });

/** The trigger is named for its step and the number of child steps it holds. */
export const Default: Story = {
  play: async ({ canvasElement }) => {
    const button = trigger(canvasElement);
    await expect(button).toHaveAccessibleName("Show 2 child steps of 3 Examine the patient");
    await expect(button).toHaveAttribute("aria-haspopup", "dialog");
    await expect(button).toHaveAttribute("aria-expanded", "false");
  },
};

/** Hovering the trigger previews the child flow; moving away closes the preview. */
export const HoverPreviewsTheFlow: Story = {
  play: async ({ canvasElement }) => {
    const body = within(document.body);
    await userEvent.hover(trigger(canvasElement));
    const card = await body.findByRole("tooltip");
    await expect(within(card).getByRole("img", { name: /^Child steps of 3 Examine the patient: Take a sample, Label the sample$/ })).toBeInTheDocument();
    await expect(within(card).queryByRole("button")).not.toBeInTheDocument();
    await userEvent.unhover(trigger(canvasElement));
    await waitFor(() => expect(body.queryByRole("tooltip")).not.toBeInTheDocument());
  },
};

/** Keyboard focus previews the flow as hover does. */
export const FocusPreviewsTheFlow: Story = {
  play: async ({ canvasElement }) => {
    await userEvent.tab();
    await expect(trigger(canvasElement)).toHaveFocus();
    await expect(await within(document.body).findByRole("tooltip")).toBeInTheDocument();
  },
};

/** A press opens the pop-over: the drawing, an Open sub-process row and one row per child step in order. */
export const PressOpensTheList: Story = {
  play: async ({ canvasElement }) => {
    const body = within(document.body);
    await userEvent.click(trigger(canvasElement));
    const dialog = await body.findByRole("dialog", { name: "Child steps of 3 Examine the patient" });
    await expect(within(dialog).getByRole("img", { name: /^Child steps of 3 Examine the patient/ })).toBeInTheDocument();
    const rows = within(dialog).getAllByRole("menuitem").map((row) => row.textContent);
    await expect(rows).toHaveLength(3);
    await expect(rows[0]).toContain("Open sub-process");
    await expect(rows[1]).toContain("Take a sample");
    await expect(rows[1]).toContain("STP-004");
    await expect(rows[1]).toContain("Manual task");
    await expect(rows[2]).toContain("Label the sample");
    // The preview is withheld while the pop-over is open, and the focus starts on the list, not on the drawing's scroll box.
    await expect(body.queryByRole("tooltip")).not.toBeInTheDocument();
    await waitFor(() => expect(dialog.contains(document.activeElement)).toBe(true));
    await expect(document.activeElement?.getAttribute("role")).toBe("menuitem");
  },
};

/** Enter on the focused trigger opens the pop-over, as a press does. */
export const EnterOpensTheList: Story = {
  play: async () => {
    await userEvent.tab();
    await userEvent.keyboard("{Enter}");
    await expect(await within(document.body).findByRole("dialog", { name: "Child steps of 3 Examine the patient" })).toBeInTheDocument();
  },
};

/** A child row opens that child step and closes the pop-over. */
export const ARowOpensTheChildStep: Story = {
  play: async ({ canvasElement, args }) => {
    const body = within(document.body);
    await userEvent.click(trigger(canvasElement));
    await userEvent.click(await body.findByRole("menuitem", { name: /Label the sample/ }));
    await expect(args.onOpenStep).toHaveBeenCalledWith("step-5");
    await waitFor(() => expect(body.queryByRole("dialog")).not.toBeInTheDocument());
  },
};

/** The Open sub-process row opens the parent as a level of its own. */
export const TheOpenRowDrillsIn: Story = {
  play: async ({ canvasElement, args }) => {
    const body = within(document.body);
    await userEvent.click(trigger(canvasElement));
    await userEvent.click(await body.findByRole("menuitem", { name: /Open sub-process/ }));
    await expect(args.onOpenSubProcess).toHaveBeenCalledWith("step-3");
  },
};

/** Escape closes the pop-over and returns the focus to the trigger without the preview coming back. */
export const EscapeReturnsTheFocus: Story = {
  play: async ({ canvasElement }) => {
    const body = within(document.body);
    await userEvent.click(trigger(canvasElement));
    const dialog = await body.findByRole("dialog");
    await waitFor(() => expect(dialog).toContainElement(document.activeElement as HTMLElement));
    await userEvent.keyboard("{Escape}");
    await waitFor(() => expect(body.queryByRole("dialog")).not.toBeInTheDocument());
    await waitFor(() => expect(trigger(canvasElement)).toHaveFocus());
    await expect(body.queryByRole("tooltip")).not.toBeInTheDocument();
  },
};

/** A view that cannot open the parent as a level (the Service blueprint) has no Open sub-process row. */
export const WithoutADrillIn: Story = {
  args: { onOpenSubProcess: undefined },
  play: async ({ canvasElement }) => {
    await userEvent.click(trigger(canvasElement));
    const dialog = await within(document.body).findByRole("dialog");
    await expect(within(dialog).queryByRole("menuitem", { name: /Open sub-process/ })).not.toBeInTheDocument();
    await expect(within(dialog).getAllByRole("menuitem")).toHaveLength(2);
  },
};

/** A step with no child steps shows no control. */
export const ParentWithNone: Story = {
  args: { step: { id: "step-2", number: "2", name: "Check the record" } },
  play: async ({ canvasElement }) => {
    await expect(within(canvasElement).queryByRole("button")).not.toBeInTheDocument();
  },
};

/** A child step with children of its own shows its count and has a row that opens the next level; its children are not listed here. */
export const NestedChildren: Story = {
  args: {
    content: (() => {
      const base = buildBpmnContent();
      return buildContent({
        ...base,
        steps: [...base.steps, buildStep({ id: "step-7", unique_code: "STP-007", name: "Check the label", parent_step_id: "step-4", position: 0, lane_id: null })],
      });
    })(),
  },
  play: async ({ canvasElement, args }) => {
    const body = within(document.body);
    await userEvent.click(trigger(canvasElement));
    const dialog = await body.findByRole("dialog");
    await expect(within(dialog).getAllByRole("menuitem")).toHaveLength(4);
    await expect(within(dialog).queryByRole("menuitem", { name: /Check the label/ })).not.toBeInTheDocument();
    await expect(within(dialog).getByRole("menuitem", { name: /Take a sample.*1 child step$/ })).toBeInTheDocument();
    await userEvent.click(within(dialog).getByRole("menuitem", { name: /Open sub-process of 3\.1 Take a sample/ }));
    await expect(args.onOpenSubProcess).toHaveBeenCalledWith("step-4");
  },
};

/** Without a drill-in (the Service blueprint) a child's count is shown and no row opens the next level. */
export const NestedChildrenWithoutADrillIn: Story = {
  args: {
    onOpenSubProcess: undefined,
    content: (() => {
      const base = buildBpmnContent();
      return buildContent({
        ...base,
        steps: [...base.steps, buildStep({ id: "step-7", unique_code: "STP-007", name: "Check the label", parent_step_id: "step-4", position: 0, lane_id: null })],
      });
    })(),
  },
  play: async ({ canvasElement }) => {
    await userEvent.click(trigger(canvasElement));
    const dialog = await within(document.body).findByRole("dialog");
    await expect(within(dialog).getAllByRole("menuitem")).toHaveLength(2);
    await expect(within(dialog).getByRole("menuitem", { name: /Take a sample.*1 child step$/ })).toBeInTheDocument();
  },
};

/** A child step that has not been saved is drawn and listed without a code. */
export const UnsavedChild: Story = {
  args: {
    content: (() => {
      const base = buildBpmnContent();
      return buildContent({
        ...base,
        steps: [...base.steps, buildStep({ id: "new:1", unique_code: "", name: "Record the result", parent_step_id: "step-3", position: 2, lane_id: null })],
      });
    })(),
  },
  play: async ({ canvasElement }) => {
    await userEvent.click(within(canvasElement).getByRole("button", { name: /^Show 3 child steps of / }));
    const dialog = await within(document.body).findByRole("dialog");
    const row = within(dialog).getByRole("menuitem", { name: /Record the result/ });
    await expect(row.textContent).not.toMatch(/STP-/);
  },
};

/** Gateways, a failure line and a message line are drawn as in the BPMN view. */
export const BranchesAndFailures: Story = {
  args: {
    content: (() => {
      const base = buildBpmnContent();
      const child = (n: number, name: string, step_type: "user_task" | "exclusive_gateway" | "manual_task", position: number) =>
        buildStep({ id: `child-${n}`, unique_code: `STP-1${n}`, name, step_type, parent_step_id: "step-3", position, lane_id: null });
      return buildContent({
        ...base,
        steps: [...base.steps.filter((s) => s.parent_step_id !== "step-3"), child(1, "Decide", "exclusive_gateway", 0),
          child(2, "Approve", "user_task", 1), child(3, "Reject", "manual_task", 2)],
        flows: [
          { id: "f-1", source_step_id: "child-1", target_step_id: "child-2", flow_kind: "sequence", label: "Approved" },
          { id: "f-2", source_step_id: "child-1", target_step_id: "child-3", flow_kind: "sequence", label: "Rejected" },
          { id: "f-3", source_step_id: "child-2", target_step_id: "child-1", flow_kind: "failure", label: "Check again" },
        ],
      });
    })(),
  },
  play: async ({ canvasElement }) => {
    await userEvent.click(within(canvasElement).getByRole("button", { name: /^Show 3 child steps of / }));
    const dialog = await within(document.body).findByRole("dialog");
    await expect(dialog.querySelectorAll("svg polyline").length).toBeGreaterThanOrEqual(3);
    await expect(dialog.textContent).toContain("Approved");
  },
};

/** Long and unbroken names keep each row to its width and the pop-over inside the window, and leave the preview within its card. */
export const LongText: Story = {
  args: {
    content: (() => {
      const base = buildBpmnContent();
      return buildContent({
        ...base,
        steps: base.steps.map((s) => (s.parent_step_id === "step-3"
          ? { ...s, name: s.id === "step-4" ? STRESS_TEXT.name : STRESS_TEXT.word }
          : s)),
      });
    })(),
  },
  play: async ({ canvasElement }) => {
    const body = within(document.body);
    await userEvent.hover(trigger(canvasElement));
    const card = await body.findByRole("tooltip");
    await expect(card.scrollWidth).toBeLessThanOrEqual(card.clientWidth + 1);
    await userEvent.unhover(trigger(canvasElement));
    await waitFor(() => expect(body.queryByRole("tooltip")).not.toBeInTheDocument());

    await userEvent.click(trigger(canvasElement));
    const dialog = await body.findByRole("dialog");
    await expect(dialog.scrollWidth).toBeLessThanOrEqual(dialog.clientWidth + 1);
    await expect(dialog.getBoundingClientRect().right).toBeLessThanOrEqual(window.innerWidth);
    for (const row of within(dialog).getAllByRole("menuitem")) {
      await expect(row.scrollWidth).toBeLessThanOrEqual(row.clientWidth + 1);
      await expect(row.getBoundingClientRect().height).toBeLessThan(100);
    }
  },
};

/** The list in the dark theme: the drawing's text takes the theme's colour and the checks for contrast pass. */
export const DarkTheme: Story = {
  globals: { theme: "dark" },
  play: async ({ canvasElement }) => {
    await userEvent.click(trigger(canvasElement));
    const dialog = await within(document.body).findByRole("dialog");
    await expect(within(dialog).getByRole("img", { name: /^Child steps of / })).toBeInTheDocument();
  },
};
