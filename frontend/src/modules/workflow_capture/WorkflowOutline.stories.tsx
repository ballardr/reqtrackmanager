import type { Meta, StoryObj } from "@storybook/react-vite";
import { useState } from "react";
import { expect, fn, userEvent, waitFor, within } from "storybook/test";

import { dragGripTo } from "../../testing/rowDrag";
import { buildUser, withRouter, withStatefulAuth, withToast } from "../../testing/storybook-helpers";
import { expectStressStable, STRESS_TEXT } from "../../testing/stressFixtures";
import { TextStress } from "../../testing/TextStress";
import { EditorHost } from "./EditorHost";
import { WorkflowOutline } from "./WorkflowOutline";
import type { WorkflowContent } from "./types";
import {
  buildActor, buildBpmnContent, buildCall, buildContent, buildDetail, buildFlowContent, buildLane, buildStep, fakeWorkflowApi,
  LOCKED_CALL, USED_BY, WORKFLOW_ID,
} from "./workflowFixtures";

const SCOPE = { kind: "project" as const, projectId: "project-1" };

/** The horizontal centre of an element, to compare where two lines run. */
const centre = (element: Element) => element.getBoundingClientRect().left + element.getBoundingClientRect().width / 2;

/** The outline of a workflow's steps: read-only, and as its author edits it over the one local content. */
const meta: Meta<typeof WorkflowOutline> = {
  title: "Modules/WorkflowCapture/WorkflowOutline",
  component: WorkflowOutline,
  decorators: [withStatefulAuth(buildUser()), withRouter("/"), withToast()],
  args: { content: buildContent(), scope: SCOPE },
  parameters: { a11y: { test: "error" } },
};
export default meta;

type Story = StoryObj<typeof WorkflowOutline>;

/** The outline over a real editor, so each change shows in the table and the Unsaved line, as on the workflow page. */
function Editable({ content = buildContent(), client = fakeWorkflowApi(), context }: { content?: WorkflowContent; client?: ReturnType<typeof fakeWorkflowApi>; context?: string }) {
  const [open, setOpen] = useState<string | null>(null);
  return (
    <EditorHost client={client} scope={SCOPE} workflow={buildDetail({ content })}>
      {(editor, edited) => (
        <>
          <p>{editor.dirty ? "Unsaved changes" : "No changes"}</p>
          <WorkflowOutline
            content={edited} scope={SCOPE} editing={{ editor, client, workflowId: WORKFLOW_ID }}
            openStepId={open} onOpenStep={setOpen} context={context}
          />
        </>
      )}
    </EditorHost>
  );
}

async function choose(canvasElement: HTMLElement, menu: string, item: string) {
  await userEvent.click(within(canvasElement).getByRole("button", { name: menu }));
  await userEvent.click(within(document.body).getByRole("menuitem", { name: item }));
}

/** A row's Step cell text: its place in the outline. */
const stepNumberOf = (row: HTMLElement) => row.querySelector('td[data-label="Step"]')?.textContent ?? null;

/** Opens a step's move menu from its grip and chooses a move. */
async function move(canvasElement: HTMLElement, step: string, item: string) {
  await userEvent.click(within(canvasElement).getByRole("button", { name: new RegExp(`^Move \\d+(\\.\\d+)* ${step}$`) }));
  await userEvent.click(within(document.body).getByRole("menuitem", { name: item }));
}

/** A visit needs the name and description; Code, Type and Calls start hidden, and so do a pool and lane every step shares. */
export const StartsWithTheColumnsAVisitNeeds: Story = {
  play: async ({ canvasElement }) => {
    const table = within(canvasElement).getByRole("table", { name: "Steps" });
    await expect(within(table).getByRole("columnheader", { name: "Name" })).toBeInTheDocument();
    await expect(within(table).getByRole("columnheader", { name: "Description" })).toBeInTheDocument();
    for (const hidden of ["Code", "Type", "Calls", "Stage", "Pool", "Lane", "Waits for"]) {
      await expect(within(table).queryByRole("columnheader", { name: hidden })).not.toBeInTheDocument();
    }
    await expect(within(table).queryByText("STP-001")).not.toBeInTheDocument();
    // The Flow column is the first data column and the Step column follows it; both are shown at once.
    await expect(within(table).getAllByRole("columnheader")[0]).toHaveTextContent("Flow");
    await expect(within(table).getAllByRole("columnheader")[1]).toHaveTextContent("Step");
    const [, first, second] = within(table).getAllByRole("row");
    await expect(stepNumberOf(first)).toBe("1");
    await expect(stepNumberOf(second)).toBe("2");
  },
};

/** The Waits for column says what a mid-flow event waits for, in one line, and a step with no trigger shows a dash. */
export const ShowsWhatAnEventWaitsFor: Story = {
  args: {
    content: buildContent({
      steps: [
        buildStep({ id: "step-1", name: "Order placed", step_type: "event", trigger: "message", trigger_detail: "Order received", position: 0 }),
        buildStep({ id: "step-2", name: "Pack", position: 1 }),
        buildStep({ id: "step-3", name: "Cool down", step_type: "event", trigger: "timer", position: 2 }),
      ],
    }),
  },
  play: async ({ canvasElement }) => {
    const table = within(canvasElement).getByRole("table", { name: "Steps" });
    await expect(within(table).getByRole("columnheader", { name: "Waits for" })).toBeInTheDocument();
    await expect(within(table).getByText("Message or input: Order received")).toBeInTheDocument();
    await expect(within(table).getByText("Timer")).toBeInTheDocument();
  },
};

/** A step's number is its place in the outline: children follow their parent's number, and a moved or added step renumbers. */
export const TheStepNumberFollowsTheOutline: Story = {
  render: () => <Editable />,
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    const numbers = () => canvas.getAllByRole("row").slice(1).map((row) => stepNumberOf(row));
    await expect(numbers()).toEqual(["1", "2"]);
    await move(canvasElement, "Fly the pattern", "Make a child of the step above");
    await waitFor(() => expect(numbers()).toEqual(["1", "1.1"]));
    await choose(canvasElement, "Actions for STP-001", "Add step below");
    const form = within(await within(document.body).findByRole("dialog", { name: "New step" }));
    await userEvent.type(form.getByRole("textbox", { name: /^Name/ }), "Between");
    await userEvent.click(form.getByRole("button", { name: "Save" }));
    await waitFor(() => expect(numbers()).toEqual(["1", "1.1", "2"]));
    await expect(within(canvas.getAllByRole("row")[3]).getByText("Between", { selector: ".cell-text" })).toBeInTheDocument();
  },
};

/** The number sorts by value, so 10 follows 9 and a nested 10.1 follows 9, both ways round. */
export const SortingByTheStepNumberIsNumeric: Story = {
  args: {
    content: buildContent({
      flows: [],
      steps: [
        ...Array.from({ length: 11 }, (_, i) => buildStep({
          id: `step-${i + 1}`, unique_code: `STP-0${String(i + 1).padStart(2, "0")}`, name: `Step ${i + 1}`, position: i, lane_id: null,
        })),
        buildStep({ id: "step-12", unique_code: "STP-012", name: "Under ten", parent_step_id: "step-10", position: 0, lane_id: null }),
      ],
    }),
  },
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    const numbers = () => canvas.getAllByRole("row").slice(1).map((row) => stepNumberOf(row));
    await expect(numbers()).toEqual(["1", "2", "3", "4", "5", "6", "7", "8", "9", "10", "10.1", "11"]);
    await userEvent.click(within(canvas.getByRole("table")).getByRole("button", { name: "Step" }));
    await waitFor(() => expect(numbers()).toEqual(["11", "10.1", "10", "9", "8", "7", "6", "5", "4", "3", "2", "1"]));
  },
};

/** A pool or lane that differs between steps is shown, since it says something about each step. */
export const ShowsPoolAndLaneWhenTheyDiffer: Story = {
  args: { content: buildBpmnContent() },
  play: async ({ canvasElement }) => {
    const table = within(canvasElement).getByRole("table", { name: "Steps" });
    await expect(within(table).getByRole("columnheader", { name: "Pool" })).toBeInTheDocument();
    await expect(within(table).getByRole("columnheader", { name: "Lane" })).toBeInTheDocument();
    await expect(within(table).queryByRole("columnheader", { name: "Type" })).not.toBeInTheDocument();
  },
};

/** The chooser brings back a hidden column, here the Code and Type, and keeps the choice over the shared defaults. */
export const TheChooserShowsAHiddenColumn: Story = {
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await userEvent.click(canvas.getByRole("button", { name: "Choose columns" }));
    await userEvent.click(within(document.body).getByRole("checkbox", { name: "Code" }));
    await userEvent.click(within(document.body).getByRole("checkbox", { name: "Type" }));
    const table = canvas.getByRole("table", { name: "Steps" });
    await expect(await within(table).findByRole("columnheader", { name: "Code" })).toBeInTheDocument();
    await expect(within(table).getByText("STP-001")).toBeInTheDocument();
    await expect(within(table).getByText("User task")).toBeInTheDocument();
  },
};

/** A step's name opens the card of its connections on hover, and on keyboard focus, with the other step's code and name. */
export const ConnectionsOpenOnHoverAndFocus: Story = {
  args: { onOpenStep: fn() },
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    const body = within(document.body);
    await userEvent.hover(canvas.getByRole("button", { name: "Plan the flight" }));
    const card = within(await body.findByRole("tooltip"));
    await expect(card.getByText("Outgoing")).toBeInTheDocument();
    await expect(card.getByText("None")).toBeInTheDocument();
    await expect(card.getByText("Plan agreed – to – 2 Fly the pattern")).toBeInTheDocument();
    await userEvent.unhover(canvas.getByRole("button", { name: "Plan the flight" }));
    await waitFor(() => expect(body.queryByRole("tooltip")).not.toBeInTheDocument());
    canvas.getByRole("button", { name: "Fly the pattern" }).focus();
    const focused = within(await body.findByRole("tooltip"));
    await expect(focused.getByText("Incoming")).toBeInTheDocument();
    await expect(focused.getByText("Plan agreed – from – 1 Plan the flight")).toBeInTheDocument();
    await userEvent.keyboard("{Escape}");
    await waitFor(() => expect(body.queryByRole("tooltip")).not.toBeInTheDocument());
  },
};

/** A connection the order implies is marked in the card; a step with no connections has no card. */
export const ImpliedConnectionsAreMarkedAndAStepWithNoneHasNoCard: Story = {
  args: {
    onOpenStep: fn(),
    content: buildContent({
      flows: [],
      steps: [
        buildStep(),
        buildStep({ id: "step-2", unique_code: "STP-002", name: "Fly the pattern", step_type: "manual_task", position: 1, lane_id: null }),
        buildStep({ id: "step-3", unique_code: "STP-003", name: "Annotate", step_type: "annotation", position: 2, lane_id: null }),
      ],
      implied_flows: [{ source_step_id: "step-1", target_step_id: "step-2", flow_kind: "sequence" }],
    }),
  },
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    const body = within(document.body);
    canvas.getByRole("button", { name: "Plan the flight" }).focus();
    await expect(within(await body.findByRole("tooltip")).getByText("Implied")).toBeInTheDocument();
    canvas.getByRole("button", { name: "Annotate" }).focus();
    await waitFor(() => expect(body.queryByRole("tooltip")).not.toBeInTheDocument());
  },
};

/** A parent's line runs from its chevron to the elbow of its last child and stops there; a leaf's branch reaches its name. */
export const DrawsAGuideLineFromTheChevronToTheLastChild: Story = {
  args: { content: buildBpmnContent() },
  play: async ({ canvasElement }) => {
    const rowOf = (name: string) => within(canvasElement).getByText(name, { selector: ".cell-text" }).closest("tr")!;
    const parent = rowOf("Examine the patient");
    await expect(parent.querySelectorAll(".tree-row__line")).toHaveLength(0);
    const stem = parent.querySelector(".tree-row__stem")!;
    const chevron = within(parent).getByRole("button", { name: /child steps of Examine the patient/ });
    const box = chevron.getBoundingClientRect();
    await expect(stem.getBoundingClientRect().top).toBeGreaterThan(box.top + box.height / 2);
    await expect(stem.getBoundingClientRect().top).toBeLessThanOrEqual(box.bottom + 1);
    await expect(Math.abs(centre(stem) - centre(chevron))).toBeLessThan(1.5);
    await expect(stem.getBoundingClientRect().bottom).toBeGreaterThanOrEqual(parent.getBoundingClientRect().bottom - 1);
    const first = rowOf("Take a sample");
    await expect(first.querySelectorAll(".tree-row__line")).toHaveLength(1);
    await expect(first.querySelector(".tree-row__line")).toHaveClass("tree-row__line--own", "tree-row__line--leaf");
    await expect(first.querySelector(".tree-row__line")).not.toHaveClass("tree-row__line--end");
    await expect(Math.abs(centre(first.querySelector(".tree-row__line")!) - centre(chevron))).toBeLessThan(1.5);
    const last = rowOf("Label the sample").querySelector(".tree-row__line")!;
    await expect(last).toHaveClass("tree-row__line--end");
    const cell = last.closest("td")!;
    await expect(last.getBoundingClientRect().top).toBeLessThanOrEqual(cell.getBoundingClientRect().top + 1);
    await expect(last.getBoundingClientRect().bottom).toBeLessThan(cell.getBoundingClientRect().bottom - 4);
  },
};

/** The fold control is a plain chevron: no outline of a button, a visible focus ring and no child-count badge. */
export const TheChevronIsPlainAndThereIsNoCountBadge: Story = {
  args: { content: buildBpmnContent() },
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    const chevron = canvas.getByRole("button", { name: "Hide the 2 child steps of Examine the patient" });
    await expect(chevron).not.toHaveClass("btn");
    await expect(getComputedStyle(chevron).borderTopStyle).toBe("none");
    await expect(canvas.queryByText(/child steps?$/)).not.toBeInTheDocument();
    await userEvent.tab();
    chevron.focus();
    await expect(chevron).toHaveFocus();
    await expect(getComputedStyle(chevron).outlineStyle).toBe("solid");
  },
};

/** A table sorted by another column is flat, so it draws no tree row. */
export const NoTreeWhileSortedByName: Story = {
  args: { content: buildBpmnContent() },
  play: async ({ canvasElement }) => {
    await userEvent.click(within(within(canvasElement).getByRole("table")).getByRole("button", { name: "Name" }));
    await expect(canvasElement.querySelector(".tree-row")).toBeNull();
  },
};

/** A parent folds its children away; the folded chevron points right and names how many it hides. */
export const FoldsChildSteps: Story = {
  args: { content: buildBpmnContent() },
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await expect(canvas.getByText("Take a sample")).toBeInTheDocument();
    await userEvent.click(canvas.getByRole("button", { name: "Hide the 2 child steps of Examine the patient" }));
    await expect(canvas.queryByText("Take a sample")).not.toBeInTheDocument();
    const closed = canvas.getByRole("button", { name: "Show the 2 child steps of Examine the patient" });
    await expect(closed).toHaveAttribute("aria-expanded", "false");
    await expect(canvasElement.querySelector(".tree-row__stem")).toBeNull();
    closed.focus();
    await userEvent.keyboard("{Enter}");
    await expect(canvas.getByText("Take a sample")).toBeInTheDocument();
  },
};

/** A connection the order implies is listed with an Implied badge in the step's editor and can be made explicit. */
export const ImpliedConnectionsCanBeMadeExplicit: Story = {
  render: () => (
    <Editable content={buildContent({ flows: [], implied_flows: [{ source_step_id: "step-1", target_step_id: "step-2", flow_kind: "sequence" }] })} />
  ),
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await choose(canvasElement, "Actions for STP-001", "Edit step");
    const panel = within(await within(document.body).findByRole("dialog", { name: "Step STP-001" }));
    await expect(panel.getByText("Implied")).toBeInTheDocument();
    await userEvent.click(panel.getByRole("button", { name: "Make explicit" }));
    await expect(canvas.getByText("Unsaved changes")).toBeInTheDocument();
    await waitFor(() => expect(panel.queryByText("Implied")).not.toBeInTheDocument());
  },
};

export const MarksTheSelectedStep: Story = {
  args: { highlightStepId: "step-2" },
  play: async ({ canvasElement }) => {
    const row = within(canvasElement).getByText("Fly the pattern", { selector: ".cell-text" }).closest("tr")!;
    await expect(within(row).getByText("Selected step")).toBeInTheDocument();
  },
};

export const NoSteps: Story = {
  args: { content: buildContent({ steps: [], flows: [] }) },
  play: async ({ canvasElement }) => {
    await expect(within(canvasElement).getByText("This workflow has no steps.")).toBeInTheDocument();
  },
};

export const AddsAStep: Story = {
  render: () => <Editable />,
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await userEvent.click(canvas.getByRole("button", { name: "New step" }));
    const form = within(await within(document.body).findByRole("dialog", { name: "New step" }));
    await userEvent.type(form.getByRole("textbox", { name: /^Name/ }), "Land");
    await userEvent.tab();
    await userEvent.click(form.getByRole("button", { name: "Save" }));
    await expect(await canvas.findByText("Land")).toBeInTheDocument();
    await expect(canvas.getByText("Unsaved changes")).toBeInTheDocument();
    await expect(within(document.body).queryByRole("dialog")).not.toBeInTheDocument();
  },
};

/** Adding a step opens no panel on it: the step's id changes when the content is stored, which would close the panel. */
export const AddingAStepOpensNoPanel: Story = {
  render: () => <Editable />,
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await userEvent.click(canvas.getByRole("button", { name: "New step" }));
    const form = within(await within(document.body).findByRole("dialog", { name: "New step" }));
    await userEvent.type(form.getByRole("textbox", { name: /^Name/ }), "Land");
    await userEvent.tab();
    await userEvent.click(form.getByRole("button", { name: "Save" }));
    await canvas.findByText("Land");
    await expect(within(document.body).queryByRole("dialog", { name: /^Step/ })).not.toBeInTheDocument();
  },
};

/** The first step has no step above, so its place fields do not say they follow one; a later step does. */
export const TheFirstStepHintsNoStepAbove: Story = {
  render: () => <Editable content={buildContent({ steps: [], flows: [] })} />,
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await userEvent.click(canvas.getByRole("button", { name: "New step" }));
    const first = within(await within(document.body).findByRole("dialog", { name: "New step" }));
    for (const [name, hint] of [["Pool", "No pool"], ["Lane", "No lane"], ["Stage", "No stage"]] as const) {
      await expect(first.getByRole("combobox", { name })).toHaveAttribute("placeholder", hint);
    }
    await userEvent.type(first.getByRole("textbox", { name: /^Name/ }), "Land");
    await userEvent.tab();
    await userEvent.click(first.getByRole("button", { name: "Save" }));
    await canvas.findByText("Land");
    await userEvent.click(canvas.getByRole("button", { name: "New step" }));
    const second = within(await within(document.body).findByRole("dialog", { name: "New step" }));
    await expect(second.getByRole("combobox", { name: "Lane" })).toHaveAttribute("placeholder", expect.stringContaining("Same as the step above"));
  },
};

/** A typed lane name that is not in the list makes a new lane for the step. */
export const AddsAStepInANewLane: Story = {
  render: () => <Editable />,
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await userEvent.click(canvas.getByRole("button", { name: "New step" }));
    const form = within(await within(document.body).findByRole("dialog", { name: "New step" }));
    await userEvent.type(form.getByRole("textbox", { name: /^Name/ }), "Review the photos");
    await userEvent.tab();
    await userEvent.type(form.getByRole("combobox", { name: "Lane" }), "Analyst");
    await userEvent.click(within(document.body).getByRole("option", { name: 'Create "Analyst"' }));
    await userEvent.click(form.getByRole("button", { name: "Save" }));
    const row = (await canvas.findByText("Review the photos", { selector: ".cell-text" })).closest("tr")!;
    await expect(within(row).getByText("Analyst")).toBeInTheDocument();
  },
};

/** Moving is by the grip's menu as well as by dragging, so it needs no drag; the first step cannot move up. */
export const ReordersSteps: Story = {
  render: () => <Editable />,
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await userEvent.click(canvas.getByRole("button", { name: "Move 1 Plan the flight" }));
    const menu = within(within(document.body).getByRole("menu"));
    await expect(menu.queryByRole("menuitem", { name: "Move up" })).not.toBeInTheDocument();
    await expect(menu.queryByRole("menuitem", { name: "Make a child of the step above" })).not.toBeInTheDocument();
    await userEvent.click(menu.getByRole("menuitem", { name: "Move down" }));
    const rows = canvas.getAllByRole("row").slice(1);
    await expect(rows[0]).toHaveTextContent("Fly the pattern");
    await expect(canvas.getByText("Unsaved changes")).toBeInTheDocument();
    // The move is confirmed with the step's new number, and can be undone from the toast.
    await expect(await within(document.body).findByText("Moved Plan the flight to step 2.")).toBeInTheDocument();
  },
};

export const NestsAStepUnderTheOneAbove: Story = {
  render: () => <Editable />,
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await move(canvasElement, "Fly the pattern", "Make a child of the step above");
    await expect(await canvas.findByRole("button", { name: "Hide the 1 child step of Plan the flight" })).toBeInTheDocument();
    await move(canvasElement, "Fly the pattern", "Move out of its parent");
    await waitFor(() => expect(canvas.queryByRole("button", { name: /child step of Plan the flight/ })).not.toBeInTheDocument());
  },
};

/** A step dragged above the first row takes the first number, and the move is confirmed with its new number. */
export const DraggingAStepRenumbersIt: Story = {
  render: () => <Editable />,
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    const numbers = () => canvas.getAllByRole("row").slice(1).map((row) => `${stepNumberOf(row)} ${within(row).getByText(/Plan the flight|Fly the pattern/, { selector: ".cell-text" }).textContent}`);
    await expect(numbers()).toEqual(["1 Plan the flight", "2 Fly the pattern"]);
    const first = canvas.getAllByRole("row")[1].getBoundingClientRect();
    const name = canvas.getAllByRole("row")[1].querySelector(".tree-row__body")!.getBoundingClientRect();
    await dragGripTo(canvas.getByRole("button", { name: "Move 2 Fly the pattern" }), name.left + 2, first.top + 1);
    await waitFor(() => expect(numbers()).toEqual(["1 Fly the pattern", "2 Plan the flight"]));
    await expect(await within(document.body).findByText("Moved Fly the pattern to step 1.")).toBeInTheDocument();
    await expect(canvas.getByText("Unsaved changes")).toBeInTheDocument();
  },
};

/** A move that changes where later steps continue from says so, with the connections the order implies that changed. */
export const AMoveSaysWhatElseItChanged: Story = {
  render: () => <Editable content={buildBpmnContent()} />,
  play: async ({ canvasElement }) => {
    await move(canvasElement, "Check the record", "Move down");
    const toast = await within(document.body).findByText(/^Moved Check the record to step/);
    await expect(toast).toBeInTheDocument();
    await expect(await within(document.body).findByText(/continue from a different pool, lane or stage|implied by the order/)).toBeInTheDocument();
  },
};

/** A table sorted by another column offers no move: the row would not go where it appears to. */
export const NoMoveWhileSortedByName: Story = {
  render: () => <Editable />,
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await userEvent.click(within(canvas.getByRole("table")).getByRole("button", { name: "Name" }));
    const grip = canvas.getByRole("button", { name: /^Move 1 Plan the flight: Sort by Step, ascending/ });
    await expect(grip).toHaveAttribute("aria-disabled", "true");
    await userEvent.click(grip);
    await expect(within(document.body).queryByRole("menu")).not.toBeInTheDocument();
    await userEvent.click(canvas.getByRole("button", { name: "Actions for STP-001" }));
    await expect(within(document.body).queryByRole("menuitem", { name: /Move/ })).not.toBeInTheDocument();
  },
};

/** A one-step workflow has nowhere to move its step: no grip, and adding a second step draws one on each. */
export const AOneStepWorkflowShowsNoGrip: Story = {
  render: () => <Editable content={buildContent({ steps: [buildStep()] })} />,
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await expect(canvas.queryByRole("button", { name: /^Move / })).not.toBeInTheDocument();
    await choose(canvasElement, "Actions for STP-001", "Add step below");
    const form = within(await within(document.body).findByRole("dialog", { name: "New step" }));
    await userEvent.type(form.getByRole("textbox", { name: /^Name/ }), "Second");
    await userEvent.click(form.getByRole("button", { name: "Save" }));
    await waitFor(() => expect(canvas.getAllByRole("button", { name: /^Move / })).toHaveLength(2));
  },
};

/** Deleting a step with children asks what becomes of them. */
export const DeletingAParentAsksAboutItsChildren: Story = {
  render: () => <Editable content={buildBpmnContent()} />,
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    const body = within(document.body);
    await choose(canvasElement, "Actions for STP-003", "Delete step");
    const dialog = within(await body.findByRole("dialog"));
    await expect(dialog.getByRole("combobox", { name: "Child steps" })).toHaveValue("move_up");
    await userEvent.click(dialog.getByRole("button", { name: "Delete step" }));
    await waitFor(() => expect(canvas.queryByText("Examine the patient")).not.toBeInTheDocument());
    await expect(canvas.getByText("Take a sample")).toBeInTheDocument();
  },
};

export const DeletingAParentWithItsChildren: Story = {
  render: () => <Editable content={buildBpmnContent()} />,
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    const body = within(document.body);
    await choose(canvasElement, "Actions for STP-003", "Delete step");
    const dialog = within(await body.findByRole("dialog"));
    await userEvent.selectOptions(dialog.getByRole("combobox", { name: "Child steps" }), "delete");
    await userEvent.click(dialog.getByRole("button", { name: "Delete step" }));
    await waitFor(() => expect(canvas.queryByText("Take a sample")).not.toBeInTheDocument());
  },
};

/** The step's editor removes a connection, which the order of the steps then implies, and adds another with its words. */
export const AddsAndRemovesAConnection: Story = {
  render: () => <Editable />,
  play: async ({ canvasElement }) => {
    const body = within(document.body);
    await choose(canvasElement, "Actions for STP-001", "Edit step");
    const panel = within(await body.findByRole("dialog", { name: "Step STP-001" }));
    await userEvent.click(panel.getByRole("button", { name: "Remove the connection to Fly the pattern" }));
    // With the explicit connection gone, the order of the steps still implies one.
    await expect(await panel.findByText("Implied")).toBeInTheDocument();
    await userEvent.click(panel.getByRole("button", { name: "Add a step this one goes to" }));
    const goesTo = within(panel.getByRole("list", { name: /^Goes to/ }));
    await userEvent.selectOptions(goesTo.getByRole("combobox", { name: /^Step/ }), "step-2");
    const words = await goesTo.findByRole("textbox", { name: "Condition" });
    await userEvent.type(words, "Agreed");
    await userEvent.tab();
    await waitFor(() => expect(goesTo.getByRole("textbox", { name: "Condition" })).toHaveValue("Agreed"));
    await expect(panel.queryByText("Implied")).not.toBeInTheDocument();
  },
};

/** A stored connection is changed in the same place: its reason and its words. */
export const EditsAConnection: Story = {
  render: () => <Editable />,
  play: async ({ canvasElement }) => {
    const body = within(document.body);
    await choose(canvasElement, "Actions for STP-001", "Edit step");
    const panel = within(await body.findByRole("dialog", { name: "Step STP-001" }));
    const goesTo = within(panel.getByRole("list", { name: /^Goes to/ }));
    const words = goesTo.getByRole("textbox", { name: "Condition" });
    await userEvent.clear(words);
    await userEvent.type(words, "Cleared");
    await userEvent.tab();
    await userEvent.selectOptions(goesTo.getByRole("combobox", { name: /^Reason/ }), "failure");
    await waitFor(() => expect(goesTo.getByRole("combobox", { name: /^Reason/ })).toHaveValue("failure"));
    await expect(goesTo.getByRole("textbox", { name: "Condition" })).toHaveValue("Cleared");
  },
};

/** A connection that already exists is refused in the row, with the reason, and is not stored. */
export const ARefusedConnectionIsExplained: Story = {
  render: () => <Editable />,
  play: async ({ canvasElement }) => {
    const body = within(document.body);
    await choose(canvasElement, "Actions for STP-001", "Edit step");
    const panel = within(await body.findByRole("dialog", { name: "Step STP-001" }));
    await userEvent.click(panel.getByRole("button", { name: "Add a step this one goes to" }));
    const rows = within(panel.getByRole("list", { name: /^Goes to/ })).getAllByRole("listitem");
    await userEvent.selectOptions(within(rows[rows.length - 1]).getByRole("combobox", { name: /^Step/ }), "step-2");
    await expect(await panel.findByText("These steps are already connected that way.")).toBeInTheDocument();
  },
};

export const OpensAStep: Story = {
  args: { onOpenStep: fn() },
  play: async ({ args, canvasElement }) => {
    await userEvent.click(within(canvasElement).getByRole("button", { name: "Fly the pattern" }));
    await expect(args.onOpenStep).toHaveBeenCalledWith("step-2");
  },
};

/** A step opened by a viewer who cannot edit shows its connections in the panel, which a touch screen reaches. */
export const AnOpenedStepShowsItsConnections: Story = {
  args: { openStepId: "step-2", onOpenStep: fn() },
  play: async ({ canvasElement }) => {
    const panel = within(await within(document.body).findByRole("dialog", { name: "Step STP-002" }));
    await expect(panel.getByText("Incoming")).toBeInTheDocument();
    await expect(panel.getByText("Plan agreed – from – 1 Plan the flight")).toBeInTheDocument();
    await expect(canvasElement).toBeTruthy();
  },
};

/** The panel of an opened step changes the content as the fields are left. */
export const EditsAnOpenedStep: Story = {
  render: () => <Editable />,
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await choose(canvasElement, "Actions for STP-002", "Edit step");
    const panel = within(await within(document.body).findByRole("dialog", { name: "Step STP-002" }));
    const name = panel.getByRole("textbox", { name: /^Name/ });
    await userEvent.clear(name);
    await userEvent.type(name, "Fly the grid");
    await userEvent.tab();
    await expect(await canvas.findByText("Fly the grid", { selector: ".cell-text" })).toBeInTheDocument();
    await expect(canvas.getByText("Unsaved changes")).toBeInTheDocument();
  },
};

/** What each step calls and which steps call this workflow; a workflow the viewer cannot open is not named. */
export const CallsAndCallers: Story = {
  decorators: [withStatefulAuth(buildUser({ ui_preferences: { column_choice_workflow_outline: ["calls"] } }))],
  args: {
    content: buildContent({
      steps: [
        buildStep({ call: buildCall() }),
        buildStep({ id: "step-2", unique_code: "STP-002", position: 1, call: LOCKED_CALL }),
      ],
      used_by: USED_BY,
    }),
  },
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await expect(canvas.getByRole("link", { name: "WFL-002 Check the aircraft" })).toHaveAttribute(
      "href", `/projects/project-1/modules/workflow_capture/workflow-2?from=${WORKFLOW_ID}`,
    );
    await expect(canvas.getAllByText("A workflow that is not available to you").length).toBeGreaterThan(0);
    const callers = canvas.getByRole("list", { name: "Callers of this workflow" });
    await expect(within(callers).getByRole("link", { name: /Inspect before flight/ })).toHaveAttribute(
      "href", "/projects/project-1/modules/workflow_capture/workflow-2?step=step-9",
    );
  },
};

/** The pieces a row draws, by what they are. */
const piecesOf = (row: Element, selector: string) => [...row.querySelectorAll(selector)];
const rowOf = (canvasElement: HTMLElement, name: string) => {
  const found = [...canvasElement.querySelectorAll("tbody tr")].find((r) => r.querySelector(".tree-row__body")?.textContent?.trim() === name) as HTMLElement | undefined;
  if (!found) throw new Error(`no row for ${name}`);
  return found;
};
/** The row's name cell, where a pointer rests to point at the row. */
const nameOf = (row: HTMLElement) => row.querySelector(".tree-row__body") as HTMLElement;

/** The Flow column is the first data column and is drawn on a fresh visit, before the Step column and the name. */
export const FlowColumnIsShownFirstOnAFreshVisit: Story = {
  args: { content: buildFlowContent() },
  play: async ({ canvasElement }) => {
    const table = within(canvasElement).getByRole("table", { name: "Steps" });
    const headings = within(table).getAllByRole("columnheader").map((h) => h.textContent);
    await expect(headings[0]).toMatch(/^Flow/);
    await expect(headings.slice(1, 3)).toEqual(["Step", "Name"]);
    await expect(canvasElement.querySelectorAll(".flow-dot").length).toBeGreaterThan(0);
    await userEvent.click(within(canvasElement).getByRole("button", { name: "Choose columns" }));
    await expect(within(document.body).getByRole("checkbox", { name: "Flow" })).toBeChecked();
  },
};

const withoutFlowChosen = withStatefulAuth(buildUser({ ui_preferences: { column_choice_workflow_outline: ["number", "description"] } }));

/** A person's saved column choice wins over the default: a choice without Flow keeps it hidden. */
export const ASavedChoiceWithoutFlowKeepsItHidden: Story = {
  decorators: [withoutFlowChosen],
  args: { content: buildFlowContent() },
  play: async ({ canvasElement }) => {
    const table = within(canvasElement).getByRole("table", { name: "Steps" });
    await expect(within(table).queryByRole("columnheader", { name: /^Flow/ })).not.toBeInTheDocument();
    await expect(canvasElement.querySelector(".flow-cell")).toBeNull();
    await userEvent.click(within(canvasElement).getByRole("button", { name: "Choose columns" }));
    await expect(within(document.body).getByRole("checkbox", { name: "Flow" })).not.toBeChecked();
  },
};

/** The Step column holds its heading and a number a few levels deep, and the freed width goes to the name. */
export const TheStepColumnIsThin: Story = {
  args: {
    content: buildContent({
      flows: [],
      steps: [
        ...Array.from({ length: 10 }, (_, i) => buildStep({
          id: `step-${i + 1}`, unique_code: `STP-0${String(i + 1).padStart(2, "0")}`, name: `Step ${i + 1}`, position: i, lane_id: null,
          description: "",
        })),
        buildStep({ id: "step-11", unique_code: "STP-011", name: "Deep one", parent_step_id: "step-10", position: 0, lane_id: null, description: "" }),
        buildStep({ id: "step-12", unique_code: "STP-012", name: "Deeper", parent_step_id: "step-11", position: 0, lane_id: null, description: "" }),
        buildStep({ id: "step-13", unique_code: "STP-013", name: "Deepest", parent_step_id: "step-12", position: 0, lane_id: null, description: "" }),
      ],
    }),
  },
  play: async ({ canvasElement }) => {
    const table = within(canvasElement).getByRole("table", { name: "Steps" });
    const heading = within(table).getByRole("columnheader", { name: "Step" });
    await expect(heading.getBoundingClientRect().width).toBeLessThanOrEqual(80);
    const name = within(table).getByRole("columnheader", { name: "Name" });
    await expect(name.getBoundingClientRect().width).toBeGreaterThan(heading.getBoundingClientRect().width * 2);
    // The deepest number (10.1.1.1) stays inside its cell.
    const cell = within(table).getByText("10.1.1.1").closest("td") as HTMLElement;
    await expect(cell.scrollWidth).toBeLessThanOrEqual(cell.clientWidth + 1);
    await expect(heading.getBoundingClientRect().width).toBeCloseTo(cell.getBoundingClientRect().width, 0);
  },
};

/** Each row draws its own piece of the lines, so the pieces of two rows meet and a dot is level with its row's name. */
export const FlowColumnDrawsTheConnectionsAsBranches: Story = {
  args: { content: buildFlowContent() },
  play: async ({ canvasElement }) => {
    const table = within(canvasElement).getByRole("table", { name: "Steps" });
    await expect(within(table).getByRole("columnheader", { name: /^Flow/ })).toBeInTheDocument();
    await expect(canvasElement.querySelectorAll(".flow-dot")).toHaveLength(10);
    // The graph is a picture: it is hidden from assistive technology, and the connections card stays the text form.
    await expect(canvasElement.querySelector(".flow-cell")).toHaveAttribute("aria-hidden", "true");

    // "Check request" to "Decide" is the main sequence: the line leaves one row where the next row's arrives.
    const check = rowOf(canvasElement, "Check request");
    const decide = rowOf(canvasElement, "Decide");
    const down = check.querySelector(".flow-line--down") as HTMLElement;
    const up = decide.querySelector(".flow-line--up") as HTMLElement;
    await expect(Math.abs(down.getBoundingClientRect().bottom - up.getBoundingClientRect().top)).toBeLessThanOrEqual(1.5);

    // A dot is level with the name's first line, however tall the row.
    for (const name of ["Receive request", "Fulfil", "Review"]) {
      const row = rowOf(canvasElement, name);
      const dot = row.querySelector(".flow-dot")!.getBoundingClientRect();
      const text = nameOf(row).getBoundingClientRect();
      await expect(Math.abs(dot.top + dot.height / 2 - (text.top + 12))).toBeLessThanOrEqual(8);
    }

    // The "Rejected" branch skips Approve and Fulfil: it starts at Decide, runs through them and ends at Reject, one lane out.
    const lane = (name: string) => piecesOf(rowOf(canvasElement, name), '.flow-branch[data-flow-edge="flow-2"]').length;
    await expect([lane("Decide"), lane("Approve"), lane("Fulfil"), lane("Reject")]).toEqual([1, 1, 1, 1]);
    await expect(lane("Check request")).toBe(0);
    // The failure is dashed and the arrow of a branch is where it arrives.
    const failure = canvasElement.querySelector(".flow-piece--failure.flow-vertical") as HTMLElement;
    await expect(getComputedStyle(failure).borderLeftStyle).toBe("dashed");
    await expect(piecesOf(rowOf(canvasElement, "Reject"), ".flow-arrow--left")).toHaveLength(1);
  },
};

/** Folding Review hides its child steps; the connections that reach them are drawn against Review. */
export const FlowColumnDrawsAFoldedParentsConnectionsOnItsRow: Story = {
  args: {
    content: buildFlowContent({
      flows: [
        { id: "flow-9", source_step_id: "step-8", target_step_id: "step-10", flow_kind: "sequence", label: "Early exit" },
      ],
    }),
  },
  play: async ({ canvasElement }) => {
    await expect(canvasElement.querySelectorAll(".flow-dot")).toHaveLength(10);
    await userEvent.click(within(canvasElement).getByRole("button", { name: /^Hide the 2 child steps of Review/ }));
    await expect(canvasElement.querySelectorAll(".flow-dot")).toHaveLength(8);
    const review = rowOf(canvasElement, "Review");
    // Collect evidence's connection to Done is drawn from the Review row; Done is the next row, so it is the main line.
    await expect(piecesOf(review, '.flow-line--down[data-flow-edge="flow-9"]')).toHaveLength(1);
  },
};

/** Expanded, Review's connection to Done runs through its child steps (thin lines, opening Review); folded, the direct line returns. */
export const FlowColumnRunsAnExpandedParentsConnectionsThroughItsSubSteps: Story = {
  render: () => <Editable content={buildFlowContent()} />,
  play: async ({ canvasElement }) => {
    const through = () => [...canvasElement.querySelectorAll(".flow-piece--through")];
    // The parent's own line is replaced by one from the child step that leads nowhere inside it (the order implies
    // Collect evidence leads to Assess); the line into the first child step is thin too.
    await expect(canvasElement.querySelector('.flow-line[data-flow-edge="flow-5"]')).toBeNull();
    await expect(canvasElement.querySelector('[data-flow-edge="flow-5@step-8"]')).toBeNull();
    await expect(canvasElement.querySelector('[data-flow-edge="flow-5@step-9"]')).not.toBeNull();
    await expect(canvasElement.querySelector('[data-flow-edge="step-7>step-8:enter"]')).not.toBeNull();
    await expect(through().length).toBeGreaterThan(0);
    await expect(getComputedStyle(through()[0]).getPropertyValue("--flow-stroke")).toBe("1px");
    // A thin line opens Review's editor, since the connection is Review's.
    await userEvent.click(canvasElement.querySelector('.flow-line[data-flow-edge="flow-5@step-9"]') as HTMLElement);
    const dialog = await within(document.body).findByRole("dialog", { name: /^Step STP-007/ });
    await expect(within(dialog).getByDisplayValue("Reviewed")).toBeInTheDocument();
    await userEvent.keyboard("{Escape}");
    await waitFor(() => expect(within(document.body).queryByRole("dialog")).not.toBeInTheDocument());
    // Folded, its direct line is back and nothing is drawn through.
    await userEvent.click(within(canvasElement).getByRole("button", { name: /^Hide the 2 child steps of Review/ }));
    await expect(through()).toHaveLength(0);
    await expect(canvasElement.querySelector('[data-flow-edge="flow-5"]')).not.toBeNull();
  },
};

/** The graph follows the outline's order: sorted by another column it is unavailable and says why, and it returns with the order. */
export const FlowColumnIsUnavailableWhileSortedAway: Story = {
  args: { content: buildFlowContent() },
  play: async ({ canvasElement }) => {
    await expect(canvasElement.querySelectorAll(".flow-dot").length).toBeGreaterThan(0);
    await userEvent.click(within(within(canvasElement).getByRole("columnheader", { name: /^Name/ })).getByRole("button", { name: /Name/ }));
    await expect(canvasElement.querySelectorAll(".flow-dot")).toHaveLength(0);
    // The heading is still there and its help gives the reason.
    await expect(within(canvasElement).getByRole("columnheader", { name: /^Flow/ })).toBeInTheDocument();
    await userEvent.click(within(within(canvasElement).getByRole("columnheader", { name: /^Flow/ })).getByRole("button", { name: /Help: Flow/ }));
    await expect(await within(document.body).findByText(/Unavailable while the steps are sorted by another column/)).toBeInTheDocument();
    await userEvent.keyboard("{Escape}");
    await userEvent.click(within(within(canvasElement).getByRole("columnheader", { name: /^Step/ })).getByRole("button"));
    await waitFor(() => expect(canvasElement.querySelectorAll(".flow-dot").length).toBeGreaterThan(0));
  },
};

/** Pointing at a row or a line highlights its connections and the rows they join; leaving clears it. */
export const FlowColumnHighlightsAConnectionAndItsRows: Story = {
  args: { content: buildFlowContent(), onOpenStep: fn() },
  play: async ({ canvasElement }) => {
    const scope = canvasElement.querySelector(".flow-scope") as HTMLElement;
    await expect(scope).not.toHaveAttribute("data-flow-active");
    // A row: Decide has two outgoing connections, so Approve and Reject are shaded with it.
    await userEvent.hover(nameOf(rowOf(canvasElement, "Decide")));
    await expect(scope).toHaveAttribute("data-flow-active", "true");
    const shaded = () => [...canvasElement.querySelectorAll("tr.flow-row--linked")].map((r) => r.querySelector(".directory-table-row-trigger")?.textContent);
    await expect(shaded()).toEqual(expect.arrayContaining(["Decide", "Approve", "Reject", "Check request"]));
    await userEvent.unhover(nameOf(rowOf(canvasElement, "Decide")));
    await waitFor(() => expect(scope).not.toHaveAttribute("data-flow-active"));
    // A line: the failure runs from Fulfil to Check request and highlights only those two rows.
    await userEvent.hover(canvasElement.querySelector('.flow-vertical[data-flow-edge="flow-4"]') as HTMLElement);
    await waitFor(() => expect(shaded().sort()).toEqual(["Check request", "Fulfil"]));
    await expect(canvasElement.querySelectorAll(".flow-piece.is-active").length).toBeGreaterThan(0);
    // Keyboard focus on a name highlights as hover does.
    await userEvent.unhover(canvasElement.querySelector('.flow-vertical[data-flow-edge="flow-4"]') as HTMLElement);
    (rowOf(canvasElement, "Approve").querySelector(".directory-table-row-trigger") as HTMLElement).focus();
    await waitFor(() => expect(scope).toHaveAttribute("data-flow-active", "true"));
  },
};

/** A line opens the editor of the step it leaves, where its connections are listed; read-only, a line is only a picture. */
export const AFlowLineOpensItsConnectionsEditor: Story = {
  render: () => <Editable content={buildFlowContent()} />,
  play: async ({ canvasElement }) => {
    await userEvent.click(canvasElement.querySelector('.flow-vertical[data-flow-edge="flow-2"]') as HTMLElement);
    const dialog = await within(document.body).findByRole("dialog", { name: /^Step STP-/ });
    await expect(within(dialog).getByDisplayValue("Rejected")).toBeInTheDocument();
  },
};

export const FlowColumnIsOnlyAPictureWhenReadOnly: Story = {
  args: { content: buildFlowContent() },
  play: async ({ canvasElement }) => {
    await expect(canvasElement.querySelector(".flow-cell--clickable")).toBeNull();
    await userEvent.click(canvasElement.querySelector('.flow-vertical[data-flow-edge="flow-2"]') as HTMLElement);
    await expect(within(document.body).queryByRole("dialog")).not.toBeInTheDocument();
  },
};

/** Two steps and an end event, with nothing after it. */
const endsAfterTwo = () => buildContent({
  flows: [],
  steps: [
    buildStep({ lane_id: null }),
    buildStep({ id: "step-2", unique_code: "STP-002", name: "Fly the pattern", step_type: "manual_task", position: 1, lane_id: null }),
    buildStep({ id: "step-3", unique_code: "STP-003", name: "Report sent", step_type: "event", flow_role: "end", position: 2, lane_id: null }),
  ],
});

/** A new step comes from the last step that is not an end event, and the form says what the order makes of it before Save. */
export const ANewStepFollowsTheLastStepAndSaysWhatItCreates: Story = {
  render: () => <Editable content={endsAfterTwo()} />,
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await userEvent.click(canvas.getByRole("button", { name: /New step/ }));
    const form = within(await within(document.body).findByRole("dialog", { name: "New step" }));
    const from = within(form.getByRole("list", { name: /^Comes from/ }));
    await expect(from.getByRole("combobox", { name: /^Step/ })).toHaveValue("step-2");
    await userEvent.type(form.getByRole("textbox", { name: /^Name/ }), "Check the log");
    const plan = within(form.getByRole("list", { name: "What will be created" }));
    await expect(plan.getByText("On completion – from – 2 Fly the pattern")).toBeInTheDocument();
    await expect(plan.getByText("On completion – to – 4 Report sent")).toBeInTheDocument();
    await userEvent.click(form.getByRole("button", { name: "Save" }));
    await waitFor(() => expect(canvas.getAllByRole("row").slice(1).map((row) => stepNumberOf(row))).toEqual(["1", "2", "3", "4"]));
    await expect(canvas.queryByText("Not connected")).not.toBeInTheDocument();
  },
};

/** A step with no connection is said to have none in the form, and is marked Not connected in the outline once it is added. */
export const AStepWithNoConnectionIsMarked: Story = {
  render: () => <Editable content={endsAfterTwo()} />,
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await userEvent.click(canvas.getByRole("button", { name: /New step/ }));
    const form = within(await within(document.body).findByRole("dialog", { name: "New step" }));
    await userEvent.click(form.getByRole("button", { name: "Remove the connection from Fly the pattern" }));
    await userEvent.type(form.getByRole("textbox", { name: /^Name/ }), "Loose");
    await expect(await form.findByText("The step is not connected: nothing leads to it and it leads to nothing.")).toBeInTheDocument();
    await userEvent.click(form.getByRole("button", { name: "Save" }));
    const row = (await canvas.findByText("Loose", { selector: ".cell-text" })).closest("tr") as HTMLElement;
    await expect(within(row).getByText("Not connected")).toBeInTheDocument();
  },
};

/** A step placed after an end event has no connection from the order, so the outline marks it. */
export const AStepAfterAnEndEventIsMarked: Story = {
  args: {
    content: buildContent({
      flows: [],
      steps: [
        ...endsAfterTwo().steps,
        buildStep({ id: "step-4", unique_code: "STP-004", name: "Orphan", position: 3, lane_id: null }),
      ],
    }),
  },
  play: async ({ canvasElement }) => {
    const row = within(canvasElement).getByText("Orphan", { selector: ".cell-text" }).closest("tr") as HTMLElement;
    await expect(within(row).getByText("Not connected")).toBeInTheDocument();
    const other = within(canvasElement).getByText("Fly the pattern", { selector: ".cell-text" }).closest("tr") as HTMLElement;
    await expect(within(other).queryByText("Not connected")).not.toBeInTheDocument();
  },
};

export const LongText: Story = {
  decorators: [
    withStatefulAuth(buildUser({
      ui_preferences: { column_choice_workflow_outline: ["number", "code", "type", "pool", "lane", "stage", "calls", "description", "flow"] },
    })),
  ],
  render: () => (
    <TextStress
      width={900}
      render={(long) => {
        const word = long ? STRESS_TEXT.word : "Pilot";
        const content = buildContent({
          lanes: [buildLane({ name: word, actor: buildActor({ name: word }) })],
          // Four steps in a tree: a root, its child, that child's child and a second child of the root.
          steps: [1, 2, 3, 4].map((n) => buildStep({
            id: `step-${n}`, unique_code: `STP-00${n}`, position: n === 4 ? 1 : 0, lane_id: n === 1 ? "lane-1" : null,
            parent_step_id: n === 1 ? null : n === 3 ? "step-2" : "step-1",
            name: long ? STRESS_TEXT.name : "Plan", description: long ? STRESS_TEXT.name : "",
            call: n >= 3 ? buildCall({ title: long ? STRESS_TEXT.name : "Check" }) : null,
          })),
          flows: [{ id: "flow-1", source_step_id: "step-1", target_step_id: "step-2", flow_kind: "sequence", label: word }],
          used_by: {
            hidden: 1,
            callers: [1, 2].map((n) => ({
              ...USED_BY.callers[0], step_id: `caller-${n}`, title: word, step_name: long ? STRESS_TEXT.name : "Inspect",
            })),
          },
        });
        return <Editable content={content} context={long ? "of the long one" : "of the short one"} />;
      }}
    />
  ),
  play: async ({ canvasElement }) => {
    await expectStressStable(canvasElement);
    // Wrapped names make tall rows, and the graph's lines still meet from one row to the next.
    let joins = 0;
    for (const table of canvasElement.querySelectorAll("table")) {
      const rows = [...table.querySelectorAll("tbody tr")];
      rows.forEach((row, i) => {
        const down = row.querySelector(".flow-line--down");
        const up = rows[i + 1]?.querySelector(".flow-line--up");
        if (!down || !up) return;
        joins += 1;
        expect(Math.abs(down.getBoundingClientRect().bottom - up.getBoundingClientRect().top)).toBeLessThanOrEqual(1.5);
      });
    }
    await expect(joins).toBeGreaterThan(0);
  },
};

/** The page's rows of the actions menu are given the sort in force, so an export follows the order shown. */
export const TheMenuFollowsTheSort: Story = {
  args: { menu: (sort) => <output aria-label="Sort of the export">{`${sort.key} ${sort.direction}`}</output> },
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    const table = canvas.getByRole("table", { name: "Steps" });
    await userEvent.click(within(within(table).getByRole("columnheader", { name: /^Name/ })).getByRole("button", { name: /Name/ }));
    await expect(await within(document.body).findByRole("status", { name: "Sort of the export" })).toHaveTextContent("name asc");
  },
};
