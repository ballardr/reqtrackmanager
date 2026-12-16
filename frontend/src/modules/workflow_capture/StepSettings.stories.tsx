import type { Meta, StoryObj } from "@storybook/react-vite";
import { expect, userEvent, waitFor, within } from "storybook/test";

import { buildUser, withRouter, withStatefulAuth, withToast } from "../../testing/storybook-helpers";
import { STRESS_TEXT } from "../../testing/stressFixtures";
import { TextStress } from "../../testing/TextStress";
import { EditorHost } from "./EditorHost";
import { StepSettings } from "./StepSettings";
import type { WorkflowContent } from "./types";
import {
  buildBpmnContent, buildCall, buildDetail, buildStep, fakeWorkflowApi, mockSharedReads, PROJECT_ID, WORKFLOW_ID,
} from "./workflowFixtures";

const SCOPE = { kind: "project" as const, projectId: PROJECT_ID };

interface HostArgs {
  content: WorkflowContent;
  stepId: string;
  editable: boolean;
  projectId?: string;
}

/** The fields of one step over a real editor, with a line that says whether anything is unsaved. */
function Host({ content, stepId, editable, projectId }: HostArgs) {
  const client = fakeWorkflowApi();
  return (
    <EditorHost client={client} scope={SCOPE} workflow={buildDetail({ content })}>
      {(editor, edited) => {
        const step = edited.steps.find((s) => s.id === stepId);
        return (
          <>
            <p>{editor.dirty ? "Unsaved changes" : "No changes"}</p>
            {step && (
              <StepSettings
                step={step} content={edited} editor={editor} editable={editable} client={client} scope={SCOPE}
                workflowId={WORKFLOW_ID} projectId={projectId}
              />
            )}
          </>
        );
      }}
    </EditorHost>
  );
}

/** The fields of a selected step: name, type, pool, lane, stage, call and description. */
const meta: Meta<typeof Host> = {
  title: "Modules/WorkflowCapture/StepSettings",
  component: Host,
  decorators: [withStatefulAuth(buildUser()), withRouter("/"), withToast()],
  beforeEach: mockSharedReads,
  args: { content: buildBpmnContent(), stepId: "step-2", editable: true },
  parameters: { a11y: { test: "error" } },
};
export default meta;

type Story = StoryObj<typeof Host>;

export const ShowsTheStepAsTheOutlineReadsIt: Story = {
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await expect(canvas.getByRole("textbox", { name: /^Name/ })).toHaveValue("Check the record");
    await expect(canvas.getByRole("combobox", { name: "Pool" })).toHaveValue("");
    await expect(canvas.getByRole("combobox", { name: "Lane" })).toHaveAttribute("placeholder", expect.stringContaining("Same as the step above"));
  },
};

/** The empty choice of a place says which value the step continues from. */
export const AnEmptyPlaceNamesWhatItContinuesFrom: Story = {
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await userEvent.click(canvas.getByRole("combobox", { name: "Lane" }));
    await expect(within(document.body).getByRole("option", { name: "Same as the step above (Nurse)" })).toBeInTheDocument();
  },
};

/** The first step has no step above to take a place from, so its empty choices read as no place. */
export const TheFirstStepHasNoStepAbove: Story = {
  args: { stepId: "step-1", content: buildBpmnContent({ steps: [buildStep({ id: "step-1", name: "Start here", lane_id: null, stage_id: null })] }) },
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    for (const [name, hint] of [["Pool", "No pool"], ["Lane", "No lane"], ["Stage", "No stage"]] as const) {
      await expect(canvas.getByRole("combobox", { name })).toHaveAttribute("placeholder", hint);
    }
  },
};

export const RenamingChangesTheContent: Story = {
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    const name = canvas.getByRole("textbox", { name: /^Name/ });
    await userEvent.clear(name);
    await userEvent.type(name, "Check the chart");
    await userEvent.tab();
    await expect(await canvas.findByText("Unsaved changes")).toBeInTheDocument();
    await expect(canvas.getByRole("textbox", { name: /^Name/ })).toHaveValue("Check the chart");
  },
};

/** A required name that is emptied returns to what it was. */
export const AnEmptiedNameReturns: Story = {
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    const name = canvas.getByRole("textbox", { name: /^Name/ });
    await userEvent.clear(name);
    await userEvent.tab();
    await expect(canvas.getByRole("textbox", { name: /^Name/ })).toHaveValue("Check the record");
    await expect(canvas.getByText("No changes")).toBeInTheDocument();
  },
};

/** A pool or lane typed in a field that the workflow does not have is made. */
export const ATypedLaneIsCreated: Story = {
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await userEvent.type(canvas.getByRole("combobox", { name: "Lane" }), "Porter");
    await userEvent.click(within(document.body).getByRole("option", { name: 'Create "Porter"' }));
    await expect(await canvas.findByDisplayValue("Porter")).toBeInTheDocument();
    await expect(canvas.getByText("Unsaved changes")).toBeInTheDocument();
  },
};

export const ChoosingALaneSetsItsPool: Story = {
  args: { stepId: "step-6" },
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await expect(canvas.getByRole("combobox", { name: "Pool" })).toHaveValue("Laboratory");
    await userEvent.click(canvas.getByRole("combobox", { name: "Pool" }));
    await userEvent.click(within(document.body).getByRole("option", { name: "Clinic" }));
    await waitFor(() => expect(canvas.getByRole("combobox", { name: "Pool" })).toHaveValue("Clinic"));
  },
};

/** Only an event has a flow role; its choices say where the flow starts or ends. */
export const AnEventHasAFlowRole: Story = {
  args: { stepId: "step-1" },
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await expect(canvas.getByRole("combobox", { name: "Flow role" })).toHaveValue("automatic");
    await userEvent.selectOptions(canvas.getByRole("combobox", { name: "Flow role" }), "end");
    await waitFor(() => expect(canvas.getByRole("combobox", { name: "Flow role" })).toHaveValue("end"));
    await expect(canvas.getByText("Unsaved changes")).toBeInTheDocument();
  },
};

/** An event says what it waits for: a trigger kind, and once one is chosen the words that name it. */
export const AnEventTakesATrigger: Story = {
  args: { stepId: "step-1" },
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await expect(canvas.getByRole("combobox", { name: "Trigger" })).toHaveValue("none");
    await expect(canvas.queryByRole("textbox", { name: /^Waits for/ })).not.toBeInTheDocument();
    await userEvent.selectOptions(canvas.getByRole("combobox", { name: "Trigger" }), "timer");
    const waits = await canvas.findByRole("textbox", { name: /^Waits for/ });
    await userEvent.type(waits, "3 days");
    await userEvent.tab();
    await expect(await canvas.findByText("Unsaved changes")).toBeInTheDocument();
    await expect(canvas.getByRole("textbox", { name: /^Waits for/ })).toHaveValue("3 days");
  },
};

/** Setting the trigger back to None removes the words with it. */
export const NoTriggerRemovesTheWords: Story = {
  args: {
    stepId: "step-1",
    content: buildBpmnContent({ steps: [buildStep({ id: "step-1", name: "Wait", step_type: "event", trigger: "message", trigger_detail: "Order received" })] }),
  },
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await expect(canvas.getByRole("textbox", { name: /^Waits for/ })).toHaveValue("Order received");
    await userEvent.selectOptions(canvas.getByRole("combobox", { name: "Trigger" }), "none");
    await waitFor(() => expect(canvas.queryByRole("textbox", { name: /^Waits for/ })).not.toBeInTheDocument());
    await expect(canvas.getByText("Unsaved changes")).toBeInTheDocument();
  },
};

/** Changing an event to another type removes its trigger field. */
export const AStepThatIsNotAnEventHasNoTrigger: Story = {
  play: async ({ canvasElement }) => {
    await expect(within(canvasElement).queryByRole("combobox", { name: "Trigger" })).not.toBeInTheDocument();
  },
};

export const AStepThatIsNotAnEventHasNoFlowRole: Story = {
  play: async ({ canvasElement }) => {
    await expect(within(canvasElement).queryByRole("combobox", { name: "Flow role" })).not.toBeInTheDocument();
  },
};

export const ChoosingAnotherTypeRemovesTheFlowRole: Story = {
  args: { stepId: "step-1" },
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await userEvent.click(canvas.getByRole("button", { name: "Type: Event" }));
    await userEvent.click(await within(document.body).findByRole("option", { name: /^Task/ }));
    await waitFor(() => expect(canvas.queryByRole("combobox", { name: "Flow role" })).not.toBeInTheDocument());
  },
};

export const AStepWithChildrenCannotCall: Story = {
  args: { stepId: "step-3" },
  play: async ({ canvasElement }) => {
    await expect(within(canvasElement).queryByRole("combobox", { name: "Calls" })).not.toBeInTheDocument();
  },
};

export const ChoosingAWorkflowToCall: Story = {
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    const calls = canvas.getByRole("combobox", { name: "Calls" });
    await waitFor(() => expect(calls).toBeEnabled());
    await userEvent.selectOptions(calls, "workflow-2");
    await expect(await canvas.findByText("Unsaved changes")).toBeInTheDocument();
  },
};

/** A stored step shows its tags, links and comments; one made in the editor says they follow the save. */
export const StoredAndNewSteps: Story = {
  args: { projectId: PROJECT_ID },
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await expect(await canvas.findByRole("heading", { name: "Comments" })).toBeInTheDocument();
    await expect(canvas.queryByText(/can be added once the step is saved/)).not.toBeInTheDocument();
  },
};

export const ANewStepHasNoRecordParts: Story = {
  args: { projectId: PROJECT_ID, stepId: "new:step-1", content: buildBpmnContent({ steps: [buildStep({ id: "new:step-1", unique_code: "", name: "Draft" })] }) },
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await expect(canvas.getByText(/Tags, links and comments can be added once the step is saved/)).toBeInTheDocument();
    await expect(canvas.queryByRole("heading", { name: "Comments" })).not.toBeInTheDocument();
  },
};

export const ReadOnly: Story = {
  args: { editable: false },
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await expect(canvas.getByRole("button", { name: /^Type:/ })).toBeDisabled();
    await expect(canvas.getByRole("combobox", { name: "Lane" })).toBeDisabled();
  },
};

export const LongText: Story = {
  render: (args) => (
    <TextStress
      width={380}
      render={(long) => {
        const content = buildBpmnContent({
          steps: [buildStep({
            name: long ? STRESS_TEXT.name : "Check", description: long ? STRESS_TEXT.name : "",
            call: buildCall({ title: long ? STRESS_TEXT.name : "Check" }),
          })],
        });
        return <Host {...args} content={content} stepId="step-1" />;
      }}
    />
  ),
  play: async ({ canvasElement }) => {
    await waitFor(() => expect(canvasElement.querySelectorAll("[data-stress]")).toHaveLength(2));
    for (const box of Array.from(canvasElement.querySelectorAll<HTMLElement>("[data-stress]"))) {
      await expect(box.scrollWidth).toBeLessThanOrEqual(box.clientWidth);
    }
  },
};

/** The trigger's words of an event keep the fields in their place at any length. */
export const LongTriggerText: Story = {
  render: (args) => (
    <TextStress
      width={380}
      render={(long) => {
        const content = buildBpmnContent({
          steps: [buildStep({ step_type: "event", trigger: "condition", trigger_detail: long ? STRESS_TEXT.name : "Stock is low" })],
        });
        return <Host {...args} content={content} stepId="step-1" />;
      }}
    />
  ),
  play: async ({ canvasElement }) => {
    await waitFor(() => expect(canvasElement.querySelectorAll("[data-stress]")).toHaveLength(2));
    for (const box of Array.from(canvasElement.querySelectorAll<HTMLElement>("[data-stress]"))) {
      await expect(box.scrollWidth).toBeLessThanOrEqual(box.clientWidth);
    }
  },
};
