/**
 * Module: modules/workflow_capture/connectionPlan.stories
 *
 * Adding a step with connections: where the step is placed, which connections the order makes and which are stored, what
 * BPMN refuses, and which steps are marked Not connected.
 */
import type { Meta, StoryObj } from "@storybook/react-vite";
import { expect } from "storybook/test";

import {
  addStepWithConnections, defaultComesFrom, isNotConnected, type WantedConnection,
} from "./connectionPlan";
import type { Step, StepType } from "./types";
import { buildContent, buildStep } from "./workflowFixtures";

const meta: Meta = { title: "Modules/WorkflowCapture/ConnectionPlan" };
export default meta;

type Story = StoryObj;

const step = (n: number, name: string, step_type: StepType, extra: Partial<Step> = {}) => buildStep({
  id: `step-${n}`, unique_code: `STP-00${n}`, name, step_type, position: n - 1, lane_id: null, ...extra,
});
const from = (stepId: string, extra: Partial<WantedConnection> = {}): WantedConnection => ({
  key: `from-${stepId}`, direction: "from", stepId, kind: "sequence", label: "", ...extra,
});
const to = (stepId: string, extra: Partial<WantedConnection> = {}): WantedConnection => ({
  key: `to-${stepId}`, direction: "to", stepId, kind: "sequence", label: "", ...extra,
});

/** Raise, Approve, then the end event. */
const linear = () => buildContent({
  lanes: [], flows: [],
  steps: [step(1, "Raise", "user_task"), step(2, "Approve", "user_task"), step(3, "Done", "event", { flow_role: "end" })],
});

const pairs = (content: ReturnType<typeof linear>) => content.implied_flows.map((f) => `${f.source_step_id}>${f.target_step_id}`);

export const AStepComesFromTheSelectionElseTheLastStepThatIsNotAnEnd: Story = {
  render: () => <p>The default step to come from.</p>,
  play: async () => {
    const content = linear();
    await expect(defaultComesFrom(content, "step-1", null)).toBe("step-1");
    await expect(defaultComesFrom(content, null, null)).toBe("step-2");
    await expect(defaultComesFrom(content, "step-3", null)).toBe("step-2");
    await expect(defaultComesFrom(buildContent({ lanes: [], flows: [], steps: [step(1, "Done", "event", { flow_role: "end" })] }), null, null)).toBeNull();
  },
};

export const AnInsertKeepsTheSequenceAroundItWithoutStoringAConnection: Story = {
  render: () => <p>An insert between two steps.</p>,
  play: async () => {
    const plan = addStepWithConnections(linear(), { name: "Check", step_type: "task" }, [from("step-1")]);
    await expect(plan.content.steps.map((s) => s.name)).toEqual(["Raise", "Check", "Approve", "Done"]);
    await expect(plan.content.flows).toEqual([]);
    await expect(pairs(plan.content)).toEqual([`step-1>${plan.id}`, `${plan.id}>step-2`, "step-2>step-3"]);
    await expect(plan.lines.map((l) => [l.how, l.text])).toEqual([
      ["order", "On completion – from – 1 Raise"], ["also", "On completion – to – 3 Approve"],
    ]);
    await expect(plan.problems).toEqual([]);
  },
};

export const AConnectionTheOrderCannotMakeIsStored: Story = {
  render: () => <p>A branch and a failure path.</p>,
  play: async () => {
    const plan = addStepWithConnections(
      linear(), { name: "Escalate", step_type: "task" },
      [from("step-1", { kind: "failure", label: "Rejected" }), to("step-3")],
    );
    await expect(plan.content.flows.map((f) => [f.flow_kind, f.label])).toEqual([["failure", "Rejected"], ["sequence", ""]]);
    await expect(plan.lines.map((l) => l.how).filter((how) => how !== "also")).toEqual(["explicit", "explicit"]);
  },
};

export const AStepThatAlreadyHasAnExitKeepsItAndGainsABranch: Story = {
  render: () => <p>A branch from a step with an exit.</p>,
  play: async () => {
    const content = buildContent({
      lanes: [], steps: [step(1, "Decide", "exclusive_gateway"), step(2, "Ship", "task"), step(3, "Done", "event")],
      flows: [{ id: "flow-1", source_step_id: "step-1", target_step_id: "step-2", flow_kind: "sequence", label: "Yes" }],
    });
    const plan = addStepWithConnections(content, { name: "Backorder", step_type: "task" }, [from("step-1", { label: "No" })]);
    await expect(plan.content.flows.map((f) => [f.source_step_id, f.target_step_id, f.label])).toEqual([
      ["step-1", "step-2", "Yes"], ["step-1", plan.id, "No"],
    ]);
  },
};

export const AConnectionBpmnRefusesIsReportedAndNotMade: Story = {
  render: () => <p>A refused connection.</p>,
  play: async () => {
    const plan = addStepWithConnections(linear(), { name: "Note", step_type: "task" }, [from("step-1", { kind: "message" })]);
    await expect(plan.content.flows).toEqual([]);
    await expect(plan.problems).toHaveLength(1);
    await expect(plan.lines[0].how).toBe("refused");
  },
};

export const AStepWithNoWayInIsMarkedAndAProcessOfOneIsNot: Story = {
  render: () => <p>The Not connected rule.</p>,
  play: async () => {
    const content = buildContent({
      lanes: [], flows: [],
      steps: [step(1, "Raise", "user_task"), step(2, "Done", "event", { flow_role: "end" }), step(3, "Orphan", "user_task")],
    });
    await expect(content.steps.map((s) => isNotConnected(content, s))).toEqual([false, false, true]);
    const alone = buildContent({ lanes: [], flows: [], steps: [step(1, "Only", "user_task")] });
    await expect(isNotConnected(alone, alone.steps[0])).toBe(false);
    const loose = addStepWithConnections(linear(), { name: "Loose", step_type: "task" }, []);
    await expect(loose.warnings.length).toBeGreaterThan(0);
  },
};
