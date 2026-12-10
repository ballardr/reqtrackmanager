import type { Meta, StoryObj } from "@storybook/react-vite";
import { expect, fn, userEvent, within } from "storybook/test";

import { buildUser, withRouter, withStatefulAuth, withToast } from "../../testing/storybook-helpers";
import { expectStressStable, STRESS_TEXT } from "../../testing/stressFixtures";
import { TextStress } from "../../testing/TextStress";
import { connectionsOf } from "./connectionsOf";
import { ConnectionGroups, StepConnectionsDialog } from "./StepConnections";
import { buildContent, buildStep } from "./workflowFixtures";

/** One step's connections: the lists the hover card, the step's panel and the dialog share. */
const meta: Meta<typeof ConnectionGroups> = {
  title: "Modules/WorkflowCapture/StepConnections",
  component: ConnectionGroups,
  decorators: [withStatefulAuth(buildUser()), withRouter("/"), withToast()],
  parameters: { a11y: { test: "error" } },
};
export default meta;

type Story = StoryObj<typeof ConnectionGroups>;

const content = buildContent({
  steps: [
    buildStep(),
    buildStep({ id: "step-2", unique_code: "STP-002", name: "Fly the pattern", position: 1, lane_id: null }),
    buildStep({ id: "step-3", unique_code: "STP-003", name: "Land", position: 2, lane_id: null }),
  ],
  flows: [
    { id: "flow-1", source_step_id: "step-1", target_step_id: "step-2", flow_kind: "sequence", label: "Plan agreed" },
    { id: "flow-2", source_step_id: "step-2", target_step_id: "step-3", flow_kind: "failure", label: "" },
  ],
});
const nameOf = (id: string) => {
  const step = content.steps.find((s) => s.id === id);
  return step ? `${step.unique_code} ${step.name}` : "";
};

export const OutgoingAndIncoming: Story = {
  args: { connections: connectionsOf(content, "step-2", nameOf), ariaLabel: "connections of STP-002" },
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await expect(within(canvas.getByRole("list", { name: "Outgoing connections of STP-002" })).getByText("STP-003 Land · Failure")).toBeInTheDocument();
    await expect(within(canvas.getByRole("list", { name: "Incoming connections of STP-002" })).getByText("STP-001 Plan the flight · Plan agreed")).toBeInTheDocument();
  },
};

/** The order of the steps implies a sequence beside the failure connection; it is marked, and read from either end. */
export const AnImpliedConnectionIsMarked: Story = {
  args: { connections: connectionsOf(content, "step-3", nameOf), ariaLabel: "connections of STP-003" },
  play: async ({ canvasElement }) => {
    const incoming = within(within(canvasElement).getByRole("list", { name: "Incoming connections of STP-003" }));
    await expect(incoming.getByText("STP-002 Fly the pattern · Failure")).toBeInTheDocument();
    await expect(incoming.getByText("STP-002 Fly the pattern")).toBeInTheDocument();
    await expect(incoming.getByText("Implied")).toBeInTheDocument();
  },
};

export const NoConnections: Story = {
  args: { connections: [], ariaLabel: "connections of STP-004" },
  play: async ({ canvasElement }) => {
    await expect(within(canvasElement).getByText("This step has no connections.")).toBeInTheDocument();
  },
};

export const RowsHaveAMenuWhenGiven: Story = {
  args: {
    connections: connectionsOf(content, "step-2", nameOf), ariaLabel: "connections of STP-002",
    menuFor: () => [{ label: "Edit connection", onSelect: fn() }],
  },
  play: async ({ canvasElement }) => {
    await expect(within(canvasElement).getAllByRole("button", { name: /^Actions for the connection to / })).toHaveLength(3);
  },
};

/** The dialog opens at once with the step's connections and a New connection button. */
export const TheDialogListsAStepsConnections: Story = {
  render: () => (
    <StepConnectionsDialog
      content={content} editor={{ edit: fn() }} stepId="step-2" nameOf={nameOf} onNew={fn()} onEdit={fn()} onClose={fn()}
    />
  ),
  play: async () => {
    const dialog = within(await within(document.body).findByRole("dialog", { name: "Connections of STP-002 Fly the pattern" }));
    await expect(dialog.getByRole("button", { name: "New connection" })).toBeInTheDocument();
    await userEvent.click(dialog.getAllByRole("button", { name: "Actions for the connection to STP-003 Land" })[0]);
    await expect(within(document.body).getByRole("menuitem", { name: "Delete connection" })).toBeInTheDocument();
  },
};

export const LongText: Story = {
  render: () => (
    <TextStress
      width={420}
      render={(long) => {
        const name = long ? STRESS_TEXT.name : "Land";
        const stress = buildContent({
          steps: [
            buildStep({ id: "step-1", unique_code: "STP-001", name: "Start", lane_id: null }),
            ...[2, 3, 4].map((n) => buildStep({ id: `step-${n}`, unique_code: `STP-00${n}`, name, position: n - 1, lane_id: null })),
          ],
          flows: [2, 3, 4].map((n) => ({
            id: `flow-${n}`, source_step_id: "step-1", target_step_id: `step-${n}`, flow_kind: "sequence" as const,
            label: long ? STRESS_TEXT.name : "Agreed",
          })),
          implied_flows: [],
        });
        const names = (id: string) => {
          const step = stress.steps.find((s) => s.id === id);
          return step ? `${step.unique_code} ${step.name}` : "";
        };
        return <ConnectionGroups connections={connectionsOf(stress, "step-1", names)} ariaLabel="connections of STP-001" menuFor={() => [{ label: "Edit connection", onSelect: fn() }]} />;
      }}
    />
  ),
  play: async ({ canvasElement }) => {
    await expectStressStable(canvasElement);
  },
};
