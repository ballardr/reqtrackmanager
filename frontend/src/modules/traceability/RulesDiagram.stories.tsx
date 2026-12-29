import type { Meta, StoryObj } from "@storybook/react-vite";
import { expect, fn, userEvent, waitFor, within } from "storybook/test";

import { STRESS_TEXT } from "../../testing/stressFixtures";
import { buildPolicyOptions, buildPolicyRules } from "./drawnPolicyFixture";
import { buildEngagementRuleOptions, buildRule, buildRuleOptions } from "./ruleFixtures";
import { RulesDiagram } from "./RulesDiagram";
import { rulesGraph } from "./rulesGraph";

const meta: Meta<typeof RulesDiagram> = {
  title: "Modules/Traceability/RulesDiagram",
  component: RulesDiagram,
  args: { rules: buildPolicyRules(), options: buildPolicyOptions(), ariaLabel: "Policy", onOpen: fn(), emptyText: "No rule is in effect." },
};
export default meta;

type Story = StoryObj<typeof RulesDiagram>;

const canvasOf = async (root: HTMLElement) => within(await within(root).findByRole("group", { name: "Policy" }, { timeout: 15000 }));

/** One box per record type and sub-type, OR where one of several is enough, dashed below Blocking, and a condition on its arrow. */
export const DrawsAWholePolicy: Story = {
  play: async ({ canvasElement, args }) => {
    const canvas = await canvasOf(canvasElement);
    await waitFor(() => expect(canvas.getAllByText(/^Decision\s\((Product|Architecture)\)$/)).toHaveLength(2));
    await expect(canvas.getAllByText("Stakeholder")).toHaveLength(1);
    await expect(canvas.getAllByText("OR")).toHaveLength(3);
    await expect(canvas.queryByText("AND")).not.toBeInTheDocument();
    await expect(await canvas.findByText(/If Status is\sCompleted\sSuperseded by/)).toBeInTheDocument();
    const lines = Array.from(canvasElement.querySelectorAll<SVGPathElement>(".react-flow__edge-path"));
    await expect(lines).toHaveLength(18);
    await expect(lines.filter((line) => getComputedStyle(line).strokeDasharray !== "none")).toHaveLength(4);
    // Every line into a box ends in an arrowhead that is painted, and no line passes over another.
    const heads = lines.map((line) => /#([^'")]+)/.exec(line.getAttribute("marker-end") ?? "")?.[1]).filter((id) => id !== undefined);
    await expect(heads).toHaveLength(15);
    for (const id of heads) await expect(getComputedStyle(document.getElementById(id)!.firstElementChild!).fill).not.toBe("none");
    await expect(lines.some((line) => /[AQC]/.test(line.getAttribute("d") ?? ""))).toBe(false);
    const question = canvas.getByLabelText(/connection from Open Question to Decision/);
    question.focus();
    await userEvent.keyboard("{Enter}");
    await waitFor(() => expect(args.onOpen).toHaveBeenCalledWith(expect.objectContaining({ id: "policy-1" })));
  },
};

/** What is needed stands left of what needs it, the first column holds what needs nothing else, and each read draws the same. */
export const RunsFromContextToWhatIsBuiltFromIt: Story = {
  play: async ({ canvasElement }) => {
    const draw = () => rulesGraph(buildPolicyRules(), buildPolicyOptions());
    const { nodes, edges } = draw();
    const box = new Map(nodes.map((node) => [node.id, node]));
    for (const edge of edges) {
      await expect(box.get(edge.target)!.x + box.get(edge.target)!.width!).toBeLessThanOrEqual(box.get(edge.source)!.x);
      const across = [edge.sourceAt!, ...edge.points!, edge.targetAt!].map((point) => point.x);
      await expect(across).toEqual([...across].sort((a, b) => b - a));
    }
    const leftmost = [...nodes].sort((a, b) => a.x - b.x)[0];
    await expect(edges.some((edge) => edge.source === leftmost.id)).toBe(false);
    await expect(draw().nodes).toEqual(nodes);
    const canvas = within(canvasElement);
    await userEvent.hover(await canvas.findByRole("button", { name: "Help: Key" }));
    await expect(await within(document.body).findByRole("tooltip")).toHaveTextContent(/context a project starts from is on the left/);
  },
};

/** Combined and nested requirements: every part under AND, one of them under OR, a count and the state of the linked record. */
export const DrawsCombinedRequirements: Story = {
  args: {
    options: buildRuleOptions(),
    rules: [buildRule({
      applies_when: { op: "condition", field: "component", operator: "equals", value: "Software" },
      requires: {
        op: "all", children: [
          { op: "link", link_types: { mode: "any" }, direction: "incoming", targets: [{ artefact_type: "requirement_action" }], min: 2 },
          {
            op: "any", children: [
              { op: "link", link_types: { mode: "any" }, direction: "outgoing", targets: [{ artefact_type: "requirement", subtype: "Stakeholder Requirement", approval: "approved" }], min: 1 },
              { op: "condition", field: "status", operator: "equals", value: "draft" },
            ],
          },
        ],
      },
    })],
  },
  play: async ({ canvasElement }) => {
    const canvas = await canvasOf(canvasElement);
    await expect(await canvas.findByText("AND")).toBeInTheDocument();
    await expect(canvas.getByText("OR")).toBeInTheDocument();
    await expect(canvas.getByText("At least 2")).toBeInTheDocument();
    await expect(canvas.getByText("Approved")).toBeInTheDocument();
    await expect(canvas.getByText("Status is Draft")).toBeInTheDocument();
  },
};

/** A condition of one linked record type is written on the line to that type, whether or not others are asked for beside it. */
export const DrawsConditionsOnLinkedRecords: Story = {
  args: {
    options: buildEngagementRuleOptions(),
    rules: [buildRule({
      requires: {
        op: "link", link_types: { mode: "any" }, direction: "outgoing", min: 1, targets: [
          { artefact_type: "requirement_action" },
          { artefact_type: "engagement", conditions: [
            { key: "engagement_covers_persona", references: [{ type: "persona", id: "pe-1", label: "Clinician" }] }, { key: "engagement_has_taken_place" },
          ] },
        ],
      },
    })],
  },
  play: async ({ canvasElement }) => {
    const canvas = await canvasOf(canvasElement);
    await expect(await canvas.findByText(/That covers persona\s+Clinician and has taken\s+place/)).toBeInTheDocument();
  },
};

/** Two rules on the same two boxes keep an arrow each, and one that links a kind to itself is a loop. */
export const KeepsParallelRulesApart: Story = {
  args: {
    options: buildRuleOptions(),
    rules: [
      buildRule(),
      buildRule({ id: "rule-2", level: "warning", applies_when: { op: "condition", field: "component", operator: "equals", value: "Hardware" } }),
      buildRule({
        id: "rule-3", source_subtype: "Stakeholder Requirement",
        requires: { op: "link", link_types: { mode: "any" }, direction: "outgoing", targets: [{ artefact_type: "requirement", subtype: "Stakeholder Requirement" }], min: 1 },
      }),
    ],
  },
  play: async ({ canvasElement }) => {
    await canvasOf(canvasElement);
    await waitFor(() => expect(canvasElement.querySelectorAll(".react-flow__edge-path").length).toBe(3));
    const paths = Array.from(canvasElement.querySelectorAll(".react-flow__edge-path")).map((line) => line.getAttribute("d"));
    await expect(new Set(paths).size).toBe(3);
  },
};

/** A rule that is switched off, hidden or not in effect asks for nothing: it is counted, not drawn. */
export const LeavesOutRulesNotInEffect: Story = {
  args: { rules: buildPolicyRules().map((rule, index) => ({ ...rule, enabled: index > 1 })) },
  play: async ({ canvasElement }) => {
    await expect(within(canvasElement).getByText("2 rules that are not in effect are not shown.")).toBeInTheDocument();
    const canvas = await canvasOf(canvasElement);
    await expect(await canvas.findByText("Persona")).toBeInTheDocument();
    await expect(canvas.queryByText("Open Question")).not.toBeInTheDocument();
  },
};

export const NoRuleInEffect: Story = {
  args: { rules: [buildRule({ enabled: false })] },
  play: async ({ canvasElement }) => {
    await expect(within(canvasElement).getByText("No rule is in effect.")).toBeInTheDocument();
  },
};

/** A long sub-type and condition make a larger box and a wrapped line, never text outside them. */
export const LongText: Story = {
  args: {
    options: buildRuleOptions(),
    rules: [buildRule({
      source_subtype: STRESS_TEXT.name.slice(0, 100), applies_when: { op: "condition", field: "component", operator: "equals", value: STRESS_TEXT.name },
      requires: { op: "link", link_types: { mode: "any" }, direction: "outgoing", targets: [{ artefact_type: "requirement", subtype: STRESS_TEXT.word.slice(0, 100) }], min: 1 },
    })],
  },
  play: async ({ canvasElement }) => {
    await canvasOf(canvasElement);
    await waitFor(() => expect(canvasElement.querySelectorAll(".react-flow__node").length).toBe(2));
    for (const node of Array.from(canvasElement.querySelectorAll<HTMLElement>(".react-flow__node"))) {
      const text = document.createRange();
      text.selectNodeContents(node);
      const [box, words] = [node.getBoundingClientRect(), text.getBoundingClientRect()];
      await expect(words.right).toBeLessThanOrEqual(box.right + 1);
      await expect(words.bottom).toBeLessThanOrEqual(box.bottom + 1);
    }
  },
};

export const DarkTheme: Story = { ...DrawsAWholePolicy, globals: { theme: "dark" } };
