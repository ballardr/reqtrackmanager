import type { Meta, StoryObj } from "@storybook/react-vite";
import { useState } from "react";
import { expect, fn, userEvent, waitFor, within } from "storybook/test";

import { buildUser, withRouter, withStatefulAuth, withToast } from "../../testing/storybook-helpers";
import { expectStressStable, STRESS_TEXT } from "../../testing/stressFixtures";
import { TextStress } from "../../testing/TextStress";
import { EditorHost } from "./EditorHost";
import { WorkflowOutline } from "./WorkflowOutline";
import type { WorkflowContent } from "./types";
import {
  buildActor, buildBpmnContent, buildCall, buildContent, buildDetail, buildLane, buildStep, fakeWorkflowApi, LOCKED_CALL,
  USED_BY, WORKFLOW_ID,
} from "./workflowFixtures";

const SCOPE = { kind: "project" as const, projectId: "project-1" };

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

export const StepsAndConnections: Story = {
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    const table = canvas.getByRole("table", { name: "Steps" });
    await expect(within(table).getByText("User task")).toBeInTheDocument();
    await expect(within(table).getByText("Manual task")).toBeInTheDocument();
    await expect(within(table).getAllByText("Pilot")).toHaveLength(2);
    await expect(canvas.getByRole("list", { name: "Connections" })).toHaveTextContent("STP-001 Plan the flight → STP-002 Fly the pattern · Plan agreed");
  },
};

/** A parent shows how many children it has and folds them away. */
export const FoldsChildSteps: Story = {
  args: { content: buildBpmnContent() },
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await expect(canvas.getByText("2 child steps")).toBeInTheDocument();
    await expect(canvas.getByText("Take a sample")).toBeInTheDocument();
    await userEvent.click(canvas.getByRole("button", { name: "Hide the child steps of Examine the patient" }));
    await expect(canvas.queryByText("Take a sample")).not.toBeInTheDocument();
    await userEvent.click(canvas.getByRole("button", { name: "Show the child steps of Examine the patient" }));
    await expect(canvas.getByText("Take a sample")).toBeInTheDocument();
  },
};

/** A connection the order implies is listed with an Implied badge and can be made explicit. */
export const ImpliedConnectionsCanBeMadeExplicit: Story = {
  render: () => (
    <Editable content={buildContent({ flows: [], implied_flows: [{ source_step_id: "step-1", target_step_id: "step-2", flow_kind: "sequence" }] })} />
  ),
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    const list = canvas.getByRole("list", { name: "Connections" });
    await expect(within(list).getByText("Implied")).toBeInTheDocument();
    await choose(canvasElement, "Actions for implied connection STP-001 Plan the flight to STP-002 Fly the pattern", "Make explicit");
    await expect(canvas.getByText("Unsaved changes")).toBeInTheDocument();
    await waitFor(() => expect(within(canvas.getByRole("list", { name: "Connections" })).queryByText("Implied")).not.toBeInTheDocument());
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
    await expect(within(canvasElement).queryByRole("heading", { name: "Connections" })).not.toBeInTheDocument();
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

/** Reordering is by menu, so it needs no pointer; the first step cannot move up. */
export const ReordersSteps: Story = {
  render: () => <Editable />,
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await userEvent.click(canvas.getByRole("button", { name: "Actions for STP-001" }));
    const menu = within(within(document.body).getByRole("menu"));
    await expect(menu.queryByRole("menuitem", { name: "Move up" })).not.toBeInTheDocument();
    await userEvent.click(menu.getByRole("menuitem", { name: "Move down" }));
    const rows = canvas.getAllByRole("row").slice(1);
    await expect(rows[0]).toHaveTextContent("Fly the pattern");
    await expect(canvas.getByText("Unsaved changes")).toBeInTheDocument();
  },
};

export const NestsAStepUnderTheOneAbove: Story = {
  render: () => <Editable />,
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await choose(canvasElement, "Actions for STP-002", "Make a child of the step above");
    await expect(await canvas.findByText("1 child step")).toBeInTheDocument();
    await choose(canvasElement, "Actions for STP-002", "Move out of its parent");
    await waitFor(() => expect(canvas.queryByText("1 child step")).not.toBeInTheDocument());
  },
};

/** A table sorted by another column offers no move: the row would not go where it appears to. */
export const NoMoveWhileSortedByName: Story = {
  render: () => <Editable />,
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await userEvent.click(within(canvas.getByRole("table")).getByRole("button", { name: "Name" }));
    await userEvent.click(canvas.getByRole("button", { name: "Actions for STP-001" }));
    await expect(within(document.body).queryByRole("menuitem", { name: /Move/ })).not.toBeInTheDocument();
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

export const AddsAndRemovesAConnection: Story = {
  render: () => <Editable />,
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    const body = within(document.body);
    await choose(canvasElement, "Actions for connection STP-001 Plan the flight to STP-002 Fly the pattern", "Delete connection");
    // With the explicit connection gone, the order of the steps still implies one.
    await expect(await within(canvas.getByRole("list", { name: "Connections" })).findByText("Implied")).toBeInTheDocument();
    await userEvent.click(canvas.getByRole("button", { name: "New connection" }));
    const form = within(await body.findByRole("dialog", { name: "New connection" }));
    await userEvent.selectOptions(form.getByRole("combobox", { name: /^From step/ }), "step-1");
    await userEvent.selectOptions(form.getByRole("combobox", { name: /^To step/ }), "step-2");
    await userEvent.type(form.getByRole("textbox", { name: "Label" }), "Agreed");
    await userEvent.click(form.getByRole("button", { name: "Save" }));
    await expect(await canvas.findByText(/STP-001 Plan the flight → STP-002 Fly the pattern · Agreed/)).toBeInTheDocument();
  },
};

/** A connection that already exists is refused in the dialog, with the reason. */
export const ARefusedConnectionIsExplained: Story = {
  render: () => <Editable />,
  play: async ({ canvasElement }) => {
    const body = within(document.body);
    await userEvent.click(within(canvasElement).getByRole("button", { name: "New connection" }));
    const form = within(await body.findByRole("dialog", { name: "New connection" }));
    await userEvent.selectOptions(form.getByRole("combobox", { name: /^From step/ }), "step-1");
    await userEvent.selectOptions(form.getByRole("combobox", { name: /^To step/ }), "step-2");
    await expect(form.getByRole("button", { name: "Save" })).toBeDisabled();
    await expect(form.getByText("These steps are already connected that way.")).toBeInTheDocument();
  },
};

export const OpensAStep: Story = {
  args: { onOpenStep: fn() },
  play: async ({ args, canvasElement }) => {
    await userEvent.click(within(canvasElement).getByRole("button", { name: /STP-002/ }));
    await expect(args.onOpenStep).toHaveBeenCalledWith("step-2");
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

export const LongText: Story = {
  render: () => (
    <TextStress
      width={900}
      render={(long) => {
        const word = long ? STRESS_TEXT.word : "Pilot";
        const content = buildContent({
          lanes: [buildLane({ name: word, actor: buildActor({ name: word }) })],
          steps: [1, 2].map((n) => buildStep({
            id: `step-${n}`, unique_code: `STP-00${n}`, position: n - 1, lane_id: n === 1 ? "lane-1" : null,
            name: long ? STRESS_TEXT.name : "Plan", description: long ? STRESS_TEXT.name : "",
            call: buildCall({ title: long ? STRESS_TEXT.name : "Check" }),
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
  },
};
