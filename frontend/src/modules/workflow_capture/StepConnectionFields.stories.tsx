import type { Meta, StoryObj } from "@storybook/react-vite";
import { useState } from "react";
import { expect, userEvent, within } from "storybook/test";

import { buildUser, withRouter, withStatefulAuth, withToast } from "../../testing/storybook-helpers";
import { expectStressStable, STRESS_TEXT } from "../../testing/stressFixtures";
import { TextStress } from "../../testing/TextStress";
import { addStepWithConnections, blankConnection, type WantedConnection } from "./connectionPlan";
import { ConnectionFields } from "./StepConnectionFields";
import { buildContent, buildStep } from "./workflowFixtures";

/** The connection fields of a step being added: where it comes from and goes to, and what that will create. */
const meta: Meta<typeof ConnectionFields> = {
  title: "Modules/WorkflowCapture/StepConnectionFields",
  component: ConnectionFields,
  decorators: [withStatefulAuth(buildUser()), withRouter("/"), withToast()],
  parameters: { a11y: { test: "error" } },
};
export default meta;

type Story = StoryObj<typeof ConnectionFields>;

const stepsOf = (name: string) => [
  buildStep({ id: "step-1", unique_code: "STP-001", name: "Raise", lane_id: null }),
  buildStep({ id: "step-2", unique_code: "STP-002", name, step_type: "exclusive_gateway", position: 1, lane_id: null }),
  buildStep({ id: "step-3", unique_code: "STP-003", name: "Done", step_type: "event", position: 2, lane_id: null }),
];

function Host({ name = "Decide", label = "Approved" }: { name?: string; label?: string }) {
  const content = buildContent({ lanes: [], flows: [], steps: stepsOf(name) });
  const [rows, setRows] = useState<WantedConnection[]>([{ ...blankConnection("from"), stepId: "step-2", label }]);
  const plan = addStepWithConnections(content, { name: "New", step_type: "task" }, rows);
  return (
    <ConnectionFields
      content={content} rows={rows} plan={plan}
      onChange={(key, patch) => setRows((prev) => prev.map((r) => (r.key === key ? { ...r, ...patch } : r)))}
      onRemove={(key) => setRows((prev) => prev.filter((r) => r.key !== key))}
      onAdd={(direction) => setRows((prev) => [...prev, blankConnection(direction)])}
    />
  );
}

/** A row has a reason, a step and its words; the plan says the connection is stored because it has words. */
export const ARowHasAReasonAStepAndItsWords: Story = {
  render: () => <Host />,
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    const from = within(canvas.getByRole("list", { name: /^Comes from/ }));
    await expect(from.getByRole("combobox", { name: /^Reason/ })).toHaveValue("sequence");
    await expect(from.getByRole("combobox", { name: /^Step/ })).toHaveValue("step-2");
    await expect(from.getByRole("textbox", { name: "Condition" })).toHaveValue("Approved");
    const plan = within(canvas.getByRole("list", { name: "What will be created" }));
    await expect(plan.getByText("Connection")).toBeInTheDocument();
    await expect(plan.getByText("Approved – from – 2 Decide")).toBeInTheDocument();
  },
};

/** An event is offered under Comes from whatever its place: a connection always wins over its flow role. */
export const AnEventIsOfferedAsASource: Story = {
  render: () => <Host />,
  play: async ({ canvasElement }) => {
    const from = within(within(canvasElement).getByRole("list", { name: /^Comes from/ }));
    await expect(within(from.getByRole("combobox", { name: /^Step/ })).getByRole("option", { name: /Done/ })).toBeInTheDocument();
  },
};

/** Adding a row adds a draft with no step; removing a row removes it. */
export const RowsAreAddedAndRemoved: Story = {
  render: () => <Host />,
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await userEvent.click(canvas.getByRole("button", { name: "Add a step this one goes to" }));
    await expect(within(canvas.getByRole("list", { name: /^Goes to/ })).getAllByRole("combobox", { name: /^Step/ })).toHaveLength(1);
    await userEvent.click(canvas.getByRole("button", { name: "Remove the connection from Decide" }));
    await expect(within(canvas.getByRole("list", { name: /^Comes from/ })).getByText("None")).toBeInTheDocument();
  },
};

/** Long step names and words keep each row the same shape. */
export const LongText: Story = {
  render: () => (
    <TextStress
      width={560}
      render={(long) => <Host name={long ? STRESS_TEXT.name : "Decide"} label={long ? STRESS_TEXT.name : "Approved"} />}
    />
  ),
  play: async ({ canvasElement }) => {
    await expectStressStable(canvasElement);
  },
};
