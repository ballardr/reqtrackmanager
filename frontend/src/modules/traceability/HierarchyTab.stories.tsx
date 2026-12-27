import type { Meta, StoryObj } from "@storybook/react-vite";
import { expectStressStable, stressText } from "../../testing/stressFixtures";
import { TextStress } from "../../testing/TextStress";
import { expect, spyOn, userEvent, waitFor, within } from "storybook/test";

import { api } from "../../api/client";
import { buildUser, withRouter, withStatefulAuth } from "../../testing/storybook-helpers";
import { HierarchyTab } from "./HierarchyTab";
import { buildHierarchy, buildRule, buildRuleOptions, RULE_PROJECT_ID } from "./ruleFixtures";
import type { Hierarchy } from "./ruleTypes";

const meta: Meta<typeof HierarchyTab> = {
  title: "Modules/Traceability/HierarchyTab",
  component: HierarchyTab,
  args: { projectId: RULE_PROJECT_ID },
  decorators: [withStatefulAuth(buildUser({ ui_preferences: {} })), withRouter("/")],
};
export default meta;

type Story = StoryObj<typeof HierarchyTab>;

/** Answers each read of the tab: the hierarchy, the rules in effect and the choices they are named from. */
function answer(path: string, hierarchy: Hierarchy, canManage = true) {
  if (path.endsWith("/options")) return buildRuleOptions();
  if (path.endsWith("/rules")) return { can_manage: canManage, rules: [buildRule()] };
  return hierarchy;
}

/** The parent kind stands above the kind that must link to it, with the rule that requires it. */
export const DrawsTheTree: Story = {
  beforeEach: () => { spyOn(api, "get").mockImplementation(async (path: string) => answer(path, buildHierarchy())); },
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await expect(await canvas.findByText("Requirement: Stakeholder Requirement")).toBeInTheDocument();
    await expect(canvas.getByText("Requirement: Project Requirement")).toBeInTheDocument();
    await expect(canvas.getByText(/Required by Project requirements derive from stakeholders: at least 1/)).toBeInTheDocument();
  },
};

/** The rules in effect as a diagram; an arrow opens its rule, with the way to its editor for a person who may edit it. */
export const ShowsTheRulesAsADiagram: Story = {
  beforeEach: () => { spyOn(api, "get").mockImplementation(async (path: string) => answer(path, buildHierarchy())); },
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await userEvent.click(await canvas.findByRole("button", { name: "Diagram" }));
    const drawing = within(await canvas.findByRole("group", { name: "Rules in effect" }, { timeout: 15000 }));
    await drawing.findByLabelText(/^Connection from Requirement/);
    await waitFor(() => expect(canvasElement.querySelectorAll(".react-flow__edge-path")).toHaveLength(1));
    drawing.getByLabelText(/^Connection from Requirement/).focus();
    await expect(drawing.getByLabelText(/^Connection from Requirement/)).toHaveFocus();
    await userEvent.keyboard("{Enter}");
    const dialog = within(await within(document.body).findByRole("dialog", { name: "Project requirements derive from stakeholders" }));
    await expect(dialog.getByRole("link", { name: "Open in project settings" })).toBeInTheDocument();
  },
};

export const Empty: Story = {
  beforeEach: () => { spyOn(api, "get").mockImplementation(async (path: string) => answer(path, { nodes: [], edges: [], roots: [] })); },
  play: async ({ canvasElement }) => {
    await expect(await within(canvasElement).findByText(/there is no hierarchy to show/)).toBeInTheDocument();
  },
};

/** Long rule and sub-type names wrap inside the tree. */
export const LongText: Story = {
  beforeEach: () => {
    let reads = 0;
    spyOn(api, "get").mockImplementation(async (path: string) => {
      if (!path.endsWith("/hierarchy")) return answer(path, buildHierarchy());
      const long = reads++ > 0;
      const found = buildHierarchy();
      const name = (node: (typeof found.nodes)[number]) => ({ ...node, subtype: stressText(long, node.subtype ?? "") });
      return {
        nodes: found.nodes.map(name), roots: found.roots.map(name),
        edges: found.edges.map((edge) => ({ ...edge, child: name(edge.child), parent: name(edge.parent), rule_name: stressText(long, edge.rule_name, "word") })),
      };
    });
  },
  render: (args) => <TextStress width={640} render={() => <HierarchyTab {...args} />} />,
  play: async ({ canvasElement }) => {
    await waitFor(() => expect(within(canvasElement).getAllByRole("region", { name: "Rule hierarchy" })).toHaveLength(2));
    await expectStressStable(canvasElement);
  },
};
