import type { Meta, StoryObj } from "@storybook/react-vite";
import { expectStressStable, stressText } from "../../testing/stressFixtures";
import { TextStress } from "../../testing/TextStress";
import { expect, spyOn, userEvent, waitFor, within } from "storybook/test";

import { api } from "../../api/client";
import { buildUser, withRouter, withStatefulAuth } from "../../testing/storybook-helpers";
import { RulesTab } from "./RulesTab";
import { buildEvaluation, buildHierarchy, buildRule, buildRuleOptions, RULE_PROJECT_ID } from "./ruleFixtures";
import type { Hierarchy } from "./ruleTypes";

const meta: Meta<typeof RulesTab> = {
  title: "Modules/Traceability/RulesTab",
  component: RulesTab,
  args: { projectId: RULE_PROJECT_ID },
  decorators: [withStatefulAuth(buildUser({ ui_preferences: {} })), withRouter("/")],
};
export default meta;

type Story = StoryObj<typeof RulesTab>;

/** Answers each read of the tab: the rules in effect, the choices they are named from, the hierarchy and a rule's results. */
function answer(path: string, hierarchy: Hierarchy, canManage = true) {
  if (path.endsWith("/options")) return buildRuleOptions();
  if (path.includes("/evaluation")) return buildEvaluation();
  if (path.endsWith("/rules")) return { can_manage: canManage, rules: [buildRule(), buildRule({ id: "rule-off", name: "Switched off", enabled: false })] };
  return hierarchy;
}

/** Chooses one of the views by its button. */
const showView = async (canvas: ReturnType<typeof within>, name: string) =>
  userEvent.click(await canvas.findByRole("button", { name }));

/** The rules in effect are listed first; a rule's results and the rule itself open from its row, and a rule that is off is not listed. */
export const ListsTheRules: Story = {
  beforeEach: () => { spyOn(api, "get").mockImplementation(async (path: string) => answer(path, buildHierarchy())); },
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    const page = within(document.body);
    const table = within(await canvas.findByRole("table", { name: "Rules in effect" }));
    await expect(table.queryByText("Switched off")).not.toBeInTheDocument();
    const name = "Project requirements derive from stakeholders";
    await userEvent.click(table.getByRole("button", { name: `Actions for ${name}` }));
    await userEvent.click(await page.findByRole("menuitem", { name: "Show results" }));
    const results = within(await page.findByRole("dialog", { name: /Results:/ }));
    await expect(await results.findByRole("heading", { name: "Child" })).toBeInTheDocument();
    await userEvent.keyboard("{Escape}");
    await waitFor(() => expect(page.queryByRole("dialog")).not.toBeInTheDocument());
    await userEvent.click(table.getByRole("button", { name: `Actions for ${name}` }));
    await userEvent.click(await page.findByRole("menuitem", { name: "Show rule" }));
    await expect(await page.findByRole("dialog", { name })).toBeInTheDocument();
  },
};

/** A person who may not read the choices a rule is named from is offered the table and the tree. */
export const WithoutTheChoicesThereIsNoDiagram: Story = {
  beforeEach: () => {
    spyOn(api, "get").mockImplementation(async (path: string) => {
      if (path.endsWith("/options")) throw new Error("Not found");
      return answer(path, buildHierarchy(), false);
    });
  },
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await canvas.findByRole("table", { name: "Rules in effect" });
    await waitFor(() => expect(canvas.queryByRole("button", { name: "Diagram" })).not.toBeInTheDocument());
    await showView(canvas, "Tree");
    await expect(await canvas.findByText(/Project requirements derive from stakeholders/)).toBeInTheDocument();
    await expect(canvas.queryByRole("button", { name: "Project requirements derive from stakeholders" })).not.toBeInTheDocument();
  },
};

/** The parent kind stands above the kind that must link to it, with the rule that requires it. */
export const DrawsTheTree: Story = {
  beforeEach: () => { spyOn(api, "get").mockImplementation(async (path: string) => answer(path, buildHierarchy())); },
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await showView(canvas, "Tree");
    await expect(await canvas.findByText("Requirement: Stakeholder Requirement")).toBeInTheDocument();
    await expect(canvas.getByText("Requirement: Project Requirement")).toBeInTheDocument();
    await expect(canvas.getByText(/Required by/)).toHaveTextContent("Required by Project requirements derive from stakeholders: at least 1");
    await userEvent.click(await canvas.findByRole("button", { name: "Project requirements derive from stakeholders" }));
    await expect(await within(document.body).findByRole("dialog", { name: "Project requirements derive from stakeholders" })).toBeInTheDocument();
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

/** Rules that ask for no link between kinds leave the tree empty. */
export const EmptyTree: Story = {
  beforeEach: () => { spyOn(api, "get").mockImplementation(async (path: string) => answer(path, { nodes: [], edges: [], roots: [] })); },
  play: async ({ canvasElement }) => {
    await showView(within(canvasElement), "Tree");
    await expect(await within(canvasElement).findByText(/there is no hierarchy to show/)).toBeInTheDocument();
  },
};

/** Long rule and type names keep the shape of the table. */
export const LongTextInTheTable: Story = {
  beforeEach: () => {
    let reads = 0;
    spyOn(api, "get").mockImplementation(async (path: string) => {
      if (!path.endsWith("/rules")) return answer(path, buildHierarchy());
      const long = reads++ > 0;
      return { can_manage: false, rules: [buildRule({ name: stressText(long, "Rule"), source_type_label: stressText(long, "Requirement", "word") })] };
    });
  },
  render: (args) => <TextStress width={1000} render={() => <RulesTab {...args} />} />,
  play: async ({ canvasElement }) => {
    await waitFor(() => expect(within(canvasElement).getAllByRole("table", { name: "Rules in effect" })).toHaveLength(2));
    await expectStressStable(canvasElement);
  },
};

/** Long rule and sub-type names wrap inside the tree. */
export const LongTextInTheTree: Story = {
  decorators: [withStatefulAuth(buildUser({ ui_preferences: { "view_mode:traceability_rules_tab": "tree" } }))],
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
  render: (args) => <TextStress width={640} render={() => <RulesTab {...args} />} />,
  play: async ({ canvasElement }) => {
    await waitFor(() => expect(within(canvasElement).getAllByRole("region", { name: "Rules in effect" })).toHaveLength(2));
    await expectStressStable(canvasElement);
  },
};
