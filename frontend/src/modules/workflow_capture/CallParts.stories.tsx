import type { Meta, StoryObj } from "@storybook/react-vite";
import { expect, fn, userEvent, waitFor, within } from "storybook/test";

import { ApiError } from "../../api/client";
import { buildUser, withRouter, withStatefulAuth, withToast } from "../../testing/storybook-helpers";
import { expectStressStable, STRESS_TEXT } from "../../testing/stressFixtures";
import { TextStress } from "../../testing/TextStress";
import { CallLink, StepCallField, UsedBySection } from "./CallParts";
import {
  buildCall, buildStep, CALL_TARGETS, fakeWorkflowApi, LOCKED_CALL, PROJECT_ID, USED_BY, WORKFLOW_ID,
} from "./workflowFixtures";

const SCOPE = { kind: "project" as const, projectId: PROJECT_ID };
const STEP = buildStep({ step_type: "call_activity" });

/** A step's call beside a diagram editor, where choosing a diagram saves it. */
const meta: Meta<typeof StepCallField> = {
  title: "Modules/WorkflowCapture/CallParts",
  component: StepCallField,
  decorators: [withStatefulAuth(buildUser()), withRouter("/"), withToast()],
  args: {
    client: fakeWorkflowApi(), scope: SCOPE, workflowId: WORKFLOW_ID, step: STEP, editable: true, pending: false, onSaved: fn(),
  },
  parameters: { a11y: { test: "error" } },
};
export default meta;

type Story = StoryObj<typeof StepCallField>;

export const ChoosingADiagramSavesIt: Story = {
  play: async ({ args, canvasElement }) => {
    const calls = within(canvasElement).getByRole("combobox", { name: "Calls" });
    await waitFor(() => expect(calls).toBeEnabled());
    await userEvent.selectOptions(calls, "diagram-called");
    await waitFor(() => expect(args.client.updateStep).toHaveBeenCalledWith(
      SCOPE, "step-1", 1, { called_diagram_id: "diagram-called" },
    ));
    await expect(args.onSaved).toHaveBeenCalled();
  },
};

export const ARefusalIsReported: Story = {
  args: {
    client: fakeWorkflowApi({
      updateStep: fn(async () => {
        throw new ApiError(400, "That call would make the diagram call itself.");
      }),
    }),
  },
  play: async ({ args, canvasElement }) => {
    const calls = within(canvasElement).getByRole("combobox", { name: "Calls" });
    await waitFor(() => expect(calls).toBeEnabled());
    await userEvent.selectOptions(calls, "diagram-called");
    await expect(await within(document.body).findByText("That call would make the diagram call itself.")).toBeInTheDocument();
    await expect(args.onSaved).not.toHaveBeenCalled();
  },
};

export const WaitsForUnsavedChanges: Story = {
  args: { pending: true, step: buildStep({ step_type: "call_activity", call: buildCall() }) },
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await expect(canvas.queryByRole("combobox")).not.toBeInTheDocument();
    await expect(canvas.getByRole("link", { name: /Check the aircraft/ })).toBeInTheDocument();
    await expect(canvas.getByText("Save the diagram to change what this step calls.")).toBeInTheDocument();
  },
};

export const ACallThatCannotBeOpened: Story = {
  args: { editable: false, step: buildStep({ step_type: "call_activity", call: LOCKED_CALL }) },
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await expect(canvas.getByText("A diagram that is not available to you")).toBeInTheDocument();
    await expect(canvas.queryByRole("link")).not.toBeInTheDocument();
  },
};

export const LongText: Story = {
  render: (args) => (
    <TextStress
      width={360}
      render={(long) => {
        const title = long ? STRESS_TEXT.name : "Check";
        const name = long ? STRESS_TEXT.word : "Main";
        return (
          <div className="stack">
            <StepCallField
              {...args}
              client={fakeWorkflowApi({
                callTargets: async () => [{ ...CALL_TARGETS[0], title, diagrams: [{ ...CALL_TARGETS[0].diagrams[0], name }] }],
              })}
              step={buildStep({ step_type: "call_activity", call: buildCall({ title, diagram_name: name }) })}
            />
            <CallLink call={buildCall({ title, diagram_name: name })} scope={SCOPE} from={WORKFLOW_ID} />
            <UsedBySection
              scope={SCOPE} diagramName={long ? "Long" : "Short"}
              usedBy={{ hidden: 2, callers: [{ ...USED_BY.callers[0], title, step_name: name }] }}
            />
          </div>
        );
      }}
    />
  ),
  play: async ({ canvasElement }) => {
    await expectStressStable(canvasElement);
  },
};
