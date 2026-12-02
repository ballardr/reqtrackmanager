import type { Meta, StoryObj } from "@storybook/react-vite";
import { expectStressStable, stressText } from "../../testing/stressFixtures";
import { TextStress } from "../../testing/TextStress";
import { expect, spyOn, waitFor, within } from "storybook/test";

import { api } from "../../api/client";
import { withRouter } from "../../testing/storybook-helpers";
import { HierarchyTab } from "./HierarchyTab";
import { buildHierarchy, RULE_PROJECT_ID } from "./ruleFixtures";

const meta: Meta<typeof HierarchyTab> = {
  title: "Modules/Traceability/HierarchyTab",
  component: HierarchyTab,
  args: { projectId: RULE_PROJECT_ID },
  decorators: [withRouter("/")],
};
export default meta;

type Story = StoryObj<typeof HierarchyTab>;

/** The parent kind stands above the kind that must link to it, with the rule that requires it. */
export const DrawsTheTree: Story = {
  beforeEach: () => { spyOn(api, "get").mockResolvedValue(buildHierarchy()); },
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await expect(await canvas.findByText("Requirement: Stakeholder Requirement")).toBeInTheDocument();
    await expect(canvas.getByText("Requirement: Project Requirement")).toBeInTheDocument();
    await expect(canvas.getByText(/Required by Project requirements derive from stakeholders: at least 1/)).toBeInTheDocument();
  },
};

export const Empty: Story = {
  beforeEach: () => { spyOn(api, "get").mockResolvedValue({ nodes: [], edges: [], roots: [] }); },
  play: async ({ canvasElement }) => {
    await expect(await within(canvasElement).findByText(/there is no hierarchy to show/)).toBeInTheDocument();
  },
};

/** Long rule and sub-type names wrap inside the tree. */
export const LongText: Story = {
  beforeEach: () => {
    let reads = 0;
    spyOn(api, "get").mockImplementation(async () => {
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
