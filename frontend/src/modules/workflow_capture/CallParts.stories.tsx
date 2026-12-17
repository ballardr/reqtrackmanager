import type { Meta, StoryObj } from "@storybook/react-vite";
import { useState } from "react";
import { expect, fn, userEvent, waitFor, within } from "storybook/test";

import { buildUser, withRouter, withStatefulAuth, withToast } from "../../testing/storybook-helpers";
import { expectStressStable, STRESS_TEXT } from "../../testing/stressFixtures";
import { TextStress } from "../../testing/TextStress";
import { callChoiceOf } from "./callChoice";
import { CallLink, CallSelect, UsedBySection } from "./CallParts";
import type { CallRef } from "./types";
import {
  buildCall, CALL_TARGETS, fakeWorkflowApi, LOCKED_CALL, PROJECT_ID, USED_BY, WORKFLOW_ID,
} from "./workflowFixtures";

const SCOPE = { kind: "project" as const, projectId: PROJECT_ID };

/** Holds the choice the way a form does, so the select shows what was chosen. */
function Host({ call, onChange, client = fakeWorkflowApi(), disabled }: {
  call: CallRef | null;
  onChange: (value: string) => void;
  client?: ReturnType<typeof fakeWorkflowApi>;
  disabled?: boolean;
}) {
  const [value, setValue] = useState(callChoiceOf(call));
  return (
    <CallSelect
      client={client} scope={SCOPE} workflowId={WORKFLOW_ID} current={call} value={value} disabled={disabled}
      onChange={(chosen) => { setValue(chosen); onChange(chosen); }}
    />
  );
}

/** The field that chooses the workflow a step calls, the link to it and the list of its callers. */
const meta: Meta<typeof Host> = {
  title: "Modules/WorkflowCapture/CallParts",
  component: Host,
  decorators: [withStatefulAuth(buildUser()), withRouter("/"), withToast()],
  args: { call: null, onChange: fn() },
  parameters: { a11y: { test: "error" } },
};
export default meta;

type Story = StoryObj<typeof Host>;

export const ChoosingAWorkflow: Story = {
  play: async ({ args, canvasElement }) => {
    const calls = within(canvasElement).getByRole("combobox", { name: "Calls" });
    await waitFor(() => expect(calls).toBeEnabled());
    await userEvent.selectOptions(calls, "workflow-2");
    await expect(args.onChange).toHaveBeenCalledWith("workflow-2");
  },
};

export const ChoosingNoWorkflow: Story = {
  args: { call: buildCall() },
  play: async ({ args, canvasElement }) => {
    const calls = within(canvasElement).getByRole("combobox", { name: "Calls" });
    await waitFor(() => expect(calls).toBeEnabled());
    await userEvent.selectOptions(calls, "");
    await expect(args.onChange).toHaveBeenCalledWith("");
  },
};

export const ACallThatCannotBeOpened: Story = {
  args: { call: LOCKED_CALL, disabled: true },
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await expect(canvas.getByRole("combobox", { name: "Calls" })).toBeDisabled();
    await expect(canvas.getByRole("option", { name: "A workflow that is not available to you" })).toBeInTheDocument();
  },
};

export const TargetsThatCannotBeLoaded: Story = {
  args: { client: fakeWorkflowApi({ callTargets: fn(async () => { throw new Error("offline"); }) }) },
  play: async ({ canvasElement }) => {
    await expect(await within(canvasElement).findByText(/offline|could not be loaded/)).toBeInTheDocument();
  },
};

export const LinksNameTheWorkflow: Story = {
  render: () => (
    <div className="stack">
      <CallLink call={buildCall()} scope={SCOPE} from={WORKFLOW_ID} />
      <CallLink call={LOCKED_CALL} scope={SCOPE} from={WORKFLOW_ID} />
      <UsedBySection scope={SCOPE} usedBy={USED_BY} />
    </div>
  ),
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await expect(canvas.getByRole("link", { name: /WFL-002 Check the aircraft$/ })).toHaveAttribute(
      "href", expect.stringContaining(`?from=${WORKFLOW_ID}`),
    );
    await expect(canvas.getByText("A workflow that is not available to you")).toBeInTheDocument();
    await expect(canvas.getByText(/1 step in workflows you cannot open calls this workflow/)).toBeInTheDocument();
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
            <Host
              {...args} call={buildCall({ title })}
              client={fakeWorkflowApi({ callTargets: async () => [{ ...CALL_TARGETS[0], title }] })}
            />
            <CallLink call={buildCall({ title })} scope={SCOPE} from={WORKFLOW_ID} />
            <UsedBySection
              scope={SCOPE} context={long ? "of the long one" : "of the short one"}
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
