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
const rowsOf = (canvas: ReturnType<typeof within>, name: string) =>
  within(canvas.getByRole("list", { name })).getAllByRole("listitem").map((row) => row.textContent);

/** Incoming is first; a connection's own label is its reason, otherwise the words of its kind. */
export const IncomingFirstThenOutgoing: Story = {
  args: { connections: connectionsOf(content, "step-2"), ariaLabel: "connections of STP-002" },
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await expect(canvas.getAllByText(/^(Incoming|Outgoing)$/).map((heading) => heading.textContent)).toEqual(["Incoming", "Outgoing"]);
    await expect(rowsOf(canvas, "Incoming connections of STP-002")).toEqual([
      expect.stringContaining("Plan agreed – from – 1 Plan the flight (STP-001)"),
    ]);
    await expect(rowsOf(canvas, "Outgoing connections of STP-002")).toEqual([
      expect.stringContaining("On failure – to – 3 Land (STP-003)"),
      expect.stringContaining("On completion – to – 3 Land (STP-003)"),
    ]);
  },
};

/** The order of the steps implies a sequence beside the failure connection; it is marked, and read from either end. */
export const AnImpliedConnectionIsMarked: Story = {
  args: { connections: connectionsOf(content, "step-3"), ariaLabel: "connections of STP-003" },
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    const incoming = within(canvas.getByRole("list", { name: "Incoming connections of STP-003" }));
    await expect(incoming.getAllByRole("listitem").map((row) => row.textContent)).toEqual([
      expect.stringContaining("On failure – from – 2 Fly the pattern (STP-002)"),
      expect.stringContaining("On completion – from – 2 Fly the pattern (STP-002)"),
    ]);
    await expect(incoming.getByText("Implied")).toBeInTheDocument();
    await expect(canvas.getByText("None")).toBeInTheDocument();
  },
};

/** The reasons of the kinds a step may have besides a sequence, each from its one label map. */
export const EveryKindHasItsReason: Story = {
  args: {
    connections: connectionsOf(buildContent({
      steps: [
        buildStep({ id: "step-1", unique_code: "STP-001", name: "Start", lane_id: null }),
        buildStep({ id: "step-2", unique_code: "STP-002", name: "Notify", lane_id: null, position: 1 }),
        buildStep({ id: "step-3", unique_code: "STP-003", name: "Note", step_type: "annotation", lane_id: null, position: 2 }),
      ],
      flows: [
        { id: "flow-1", source_step_id: "step-1", target_step_id: "step-2", flow_kind: "message", label: "" },
        { id: "flow-2", source_step_id: "step-1", target_step_id: "step-3", flow_kind: "association", label: "" },
        { id: "flow-3", source_step_id: "step-1", target_step_id: "step-2", flow_kind: "sequence", label: "" },
      ],
    }), "step-1"),
    ariaLabel: "connections of STP-001",
  },
  play: async ({ canvasElement }) => {
    const outgoing = rowsOf(within(canvasElement), "Outgoing connections of STP-001").join("|");
    for (const reason of ["On message – to – 2 Notify", "Associated with – to – 3 Note", "On completion – to – 2 Notify"]) {
      await expect(outgoing).toContain(reason);
    }
  },
};

/** A step with no connection at one end says None there and no list. */
export const NoConnections: Story = {
  args: { connections: [], ariaLabel: "connections of STP-004" },
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await expect(canvas.getAllByText("None")).toHaveLength(2);
    await expect(canvas.queryByRole("list")).not.toBeInTheDocument();
  },
};

/** A row opens the step at the other end. */
export const ARowOpensTheOtherStep: Story = {
  args: { connections: connectionsOf(content, "step-2"), ariaLabel: "connections of STP-002", onOpenStep: fn() },
  play: async ({ canvasElement, args }) => {
    await userEvent.click(within(canvasElement).getByRole("button", { name: "Open Plan agreed – from – 1 Plan the flight (STP-001)" }));
    await expect(args.onOpenStep).toHaveBeenCalledWith("step-1");
  },
};

export const RowsHaveAMenuWhenGiven: Story = {
  args: {
    connections: connectionsOf(content, "step-2"), ariaLabel: "connections of STP-002",
    menuFor: () => [{ label: "Edit connection", onSelect: fn() }],
  },
  play: async ({ canvasElement }) => {
    await expect(within(canvasElement).getAllByRole("button", { name: /^Actions for the connection (to|from) / })).toHaveLength(3);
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
    await userEvent.click(dialog.getAllByRole("button", { name: "Actions for the connection to 3 Land" })[0]);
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
        return <ConnectionGroups connections={connectionsOf(stress, "step-1")} ariaLabel="connections of STP-001" menuFor={() => [{ label: "Edit connection", onSelect: fn() }]} />;
      }}
    />
  ),
  play: async ({ canvasElement }) => {
    await expectStressStable(canvasElement);
  },
};
